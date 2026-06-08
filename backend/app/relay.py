"""
Pyrogram relay client (userbot) with asyncio.Queue for rate-limited actions.
"""

import asyncio
import logging
import random
import time
from typing import Optional

from pyrogram import Client
from pyrogram.errors import FloodWait
from pyrogram.types import Message

from . import config
from . import database as db
from . import wallet

logger = logging.getLogger(__name__)


# ── Relay Action Queue ─────────────────────────────────────────────
# Each item is a tuple: (action_type, params, user_id)
#   action_type: "send_gift" | "transfer_channel" | "send_message"
RelayAction = tuple[str, dict, int]

_action_queue: asyncio.Queue[RelayAction] = asyncio.Queue()
_worker_task: Optional[asyncio.Task] = None
_relay_client: Optional[Client] = None

# Track user withdrawal rates: user_id -> list of timestamps
_user_withdrawals: dict[int, list[float]] = {}


def _check_withdrawal_limit(user_id: int) -> bool:
    """Check if user has exceeded the hourly withdrawal limit."""
    now = time.time()
    window = 3600  # 1 hour

    if user_id not in _user_withdrawals:
        _user_withdrawals[user_id] = []
        return True

    # Prune old entries
    _user_withdrawals[user_id] = [
        ts for ts in _user_withdrawals[user_id] if now - ts < window
    ]

    if len(_user_withdrawals[user_id]) >= config.MAX_WITHDRAWALS_PER_HOUR:
        return False

    return True


def _record_withdrawal(user_id: int):
    if user_id not in _user_withdrawals:
        _user_withdrawals[user_id] = []
    _user_withdrawals[user_id].append(time.time())


# ── Queue Worker ───────────────────────────────────────────────────
async def queue_worker():
    """
    Single worker that processes relay actions from the queue.
    Each action has a 3-5 second gap. FloodWait adds N+2 seconds.
    """
    logger.info("Relay queue worker started")
    while True:
        action_type, params, user_id = await _action_queue.get()

        if db.is_emergency_stop():
            logger.warning("Emergency stop active — skipping action")
            _action_queue.task_done()
            continue

        try:
            await _process_action(action_type, params, user_id)
        except FloodWait as e:
            wait_time = e.value + 2
            logger.warning(
                "FloodWait: sleeping %ds before retrying", wait_time
            )
            await asyncio.sleep(wait_time)
            # Re-queue the action for retry
            await _action_queue.put((action_type, params, user_id))
        except Exception as exc:
            logger.exception(
                "Queue worker error processing %s: %s", action_type, exc
            )
        finally:
            _action_queue.task_done()
            # 3-5 second gap between actions
            delay = random.uniform(
                config.RELAY_ACTION_DELAY_MIN,
                config.RELAY_ACTION_DELAY_MAX,
            )
            await asyncio.sleep(delay)


async def _process_action(action_type: str, params: dict, user_id: int):
    """Process a single relay action."""
    client = get_client()
    if not client:
        logger.error("Cannot process action: relay client not available")
        return

    if action_type == "send_message":
        chat_id = params.get("chat_id")
        text = params.get("text")
        if chat_id and text:
            await client.send_message(chat_id, text)

    elif action_type == "reply_to_message":
        chat_id = params.get("chat_id")
        msg_id = params.get("message_id")
        text = params.get("text")
        if chat_id and msg_id and text:
            await client.send_message(chat_id, text, reply_to_message_id=msg_id)

    elif action_type == "forward_gift":
        # Forwards / sends a gift message somewhere
        chat_id = params.get("chat_id")
        from_chat_id = params.get("from_chat_id")
        msg_id = params.get("message_id")
        if chat_id and from_chat_id and msg_id:
            await client.forward_messages(
                chat_id=chat_id,
                from_chat_id=from_chat_id,
                message_ids=[msg_id],
            )

    else:
        logger.warning("Unknown action type: %s", action_type)


# ── Public API ─────────────────────────────────────────────────────
def enqueue(action_type: str, params: dict, user_id: int) -> bool:
    """
    Add an action to the relay queue.
    Returns False if the queue is too large or user exceeded withdrawal limit.
    """
    if db.is_emergency_stop():
        logger.warning("Cannot enqueue: emergency stop active")
        return False

    if action_type in ("send_gift", "forward_gift"):
        if not _check_withdrawal_limit(user_id):
            logger.warning("User %d: withdrawal limit exceeded", user_id)
            return False
        _record_withdrawal(user_id)

    _action_queue.put_nowait((action_type, params, user_id))
    return True


async def start_worker():
    """Start the queue worker task."""
    global _worker_task
    if _worker_task is None or _worker_task.done():
        _worker_task = asyncio.create_task(queue_worker())
        logger.info("Relay queue worker started")


async def stop_worker():
    """Stop the queue worker gracefully."""
    global _worker_task
    if _worker_task and not _worker_task.done():
        _worker_task.cancel()
        try:
            await _worker_task
        except asyncio.CancelledError:
            pass
        _worker_task = None
        logger.info("Relay queue worker stopped")


def clear_queue():
    """Clear all pending actions (used by emergency stop)."""
    while not _action_queue.empty():
        try:
            _action_queue.get_nowait()
            _action_queue.task_done()
        except asyncio.QueueEmpty:
            break
    logger.info("Relay queue cleared: %d items removed", _action_queue.qsize())


# ── Pyrogram Client ────────────────────────────────────────────────

def start_client() -> Client:
    """Start and return the Pyrogram userbot client."""
    global _relay_client
    app = Client(
        name="relay_bot",
        workdir=config.SESSION_PATH,
        api_id=config.API_ID,
        api_hash=config.API_HASH,
        in_memory=False,
    )
    app.start()
    _relay_client = app
    logger.info("Pyrogram relay client started")
    return app


def get_client() -> Optional[Client]:
    return _relay_client


def stop_client():
    """Stop the Pyrogram client."""
    global _relay_client
    if _relay_client:
        try:
            _relay_client.stop()
        except Exception:
            pass
        _relay_client = None
        logger.info("Pyrogram relay client stopped")


# ── Raw Update Handler Registration ────────────────────────────────
def register_handlers(client: Client):
    """Register update handlers on the Pyrogram client."""

    @client.on_raw_update()
    async def raw_update_handler(client, update, users, chats):
        from pyrogram.raw import types as raw_types
        from .gift_handler import handle_incoming_gift as _h

        # ── Incoming StarGift (messageActionStarGift) ──────────
        if isinstance(update, raw_types.UpdateNewMessage):
            msg = update.message
            if isinstance(getattr(msg, "action", None), raw_types.MessageActionStarGift):
                await _h(client, msg, users, chats)




# ── Gift callbacks from API ────────────────────────────────────────
async def send_gift_via_relay(
    gift_db_id: int,
    owner_user_id: int,
    to_username: str,
) -> bool:
    """
    Send an app-stored gift to a Telegram user via the relay.
    Adds action to queue.
    """
    gift = db.get_gift(gift_db_id)
    if not gift:
        logger.error("Gift %d not found", gift_db_id)
        return False

    if gift["owner_id"] != owner_user_id:
        logger.error(
            "User %d does not own gift %d", owner_user_id, gift_db_id
        )
        return False

    if gift["status"] != "active":
        logger.error("Gift %d not active (status=%s)", gift_db_id, gift["status"])
        return False

    tg_id = gift["telegram_message_id"]
    if not tg_id:
        logger.error("Gift %d has no telegram_message_id", gift_db_id)
        return False

    # The relay's own chat ID (where it received the gift)
    relay_me = get_client().me.id if get_client() else None
    if not relay_me:
        logger.error("Relay client not available")
        return False

    enqueue("forward_gift", {
        "chat_id": to_username,
        "from_chat_id": relay_me,
        "message_id": tg_id,
    }, owner_user_id)

    # Mark gift as sent
    db.update_gift_status(gift_db_id, "sent")

    db.add_transaction(
        user_id=owner_user_id,
        tx_type="gift_sent",
        amount=f"-{gift['stars_amount'] or 0}",
        reference_id=gift_db_id,
        metadata={"to_username": to_username},
    )

    return True