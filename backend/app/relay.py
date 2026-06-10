"""
Pyrogram relay client (userbot) with asyncio.Queue for rate-limited actions.
"""

import asyncio
import logging
import queue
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

_action_queue: queue.Queue[RelayAction] = queue.Queue()
_worker_task: Optional[asyncio.Task] = None
_relay_client: Optional[Client] = None
_worker_loop: Optional[asyncio.AbstractEventLoop] = None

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
        action_type, params, user_id = await asyncio.to_thread(_action_queue.get)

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
            _action_queue.put_nowait((action_type, params, user_id))
        except Exception as exc:
            logger.exception(
                "Queue worker error processing %s: %s", action_type, exc
            )
        finally:
            _action_queue.task_done()  # type: ignore[no-untyped-call]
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
        # Fallback forward / sends a gift message somewhere
        chat_id = params.get("chat_id")
        from_chat_id = params.get("from_chat_id")
        msg_id = params.get("message_id")
        if chat_id and from_chat_id and msg_id:
            await client.forward_messages(
                chat_id=chat_id,
                from_chat_id=from_chat_id,
                message_ids=[msg_id],
            )

    elif action_type == "transfer_gift":
        gift_db_id = params.get("gift_db_id")
        to_username = params.get("to_username")
        msg_id = params.get("message_id")
        if gift_db_id and to_username and msg_id:
            try:
                from pyrogram.raw import functions, types
                to_peer = await client.resolve_peer(to_username)
                await client.invoke(
                    functions.payments.TransferStarGift(
                        stargift=types.InputSavedStarGiftUser(msg_id=msg_id),
                        to_id=to_peer
                    )
                )
                
                # Check if the recipient is registered in our database
                recipient_tg_id = getattr(to_peer, "user_id", None)
                recipient_user = None
                if recipient_tg_id:
                    recipient_user = await asyncio.to_thread(db.get_user_by_telegram_id, recipient_tg_id)
                
                gift = await asyncio.to_thread(db.get_gift, gift_db_id)
                if recipient_user:
                    # Transfer database ownership to the registered recipient and keep active
                    def transfer_db():
                        conn = db.get_connection()
                        try:
                            with conn:
                                if not conn.in_transaction:
                                    conn.execute("BEGIN IMMEDIATE")
                                gift_status = conn.execute("SELECT status FROM gifts WHERE id = ?", (gift_db_id,)).fetchone()
                                if gift_status and gift_status["status"] == "sending":
                                    conn.execute(
                                        "UPDATE gifts SET owner_id = ?, status = 'active' WHERE id = ?",
                                        (recipient_user["id"], gift_db_id)
                                    )
                        except Exception as e:
                            logger.error("DB error in transfer_db: %s", e)
                    await asyncio.to_thread(transfer_db)
                    logger.info("Successfully transferred gift %d to registered user %s (user_id=%d)", gift_db_id, to_username, recipient_user["id"])
                else:
                    # Mark sent for unregistered user
                    await asyncio.to_thread(db.revert_gift_status, gift_db_id, "sending", "sent")
                    logger.info("Successfully transferred gift %d to unregistered user %s", gift_db_id, to_username)

                await asyncio.to_thread(
                    db.add_transaction,
                    user_id=user_id,
                    tx_type="gift_sent",
                    amount=f"-{gift['stars_amount'] or 0}",
                    reference_id=gift_db_id,
                    metadata={"to_username": to_username},
                )
                if recipient_user:
                    # Add transaction for the recipient
                    await asyncio.to_thread(
                        db.add_transaction,
                        user_id=recipient_user["id"],
                        tx_type="gift_received",
                        amount=f"+{gift['stars_amount'] or 0}",
                        reference_id=gift_db_id,
                        metadata={"from_username": to_username},
                    )
            except Exception as e:
                logger.error("Failed to transfer gift %d: %s", gift_db_id, e)
                # Revert to active in database atomically if still in sending state
                await asyncio.to_thread(db.revert_gift_status, gift_db_id, "sending", "active")

    elif action_type == "transfer_channel":
        chat_id = params.get("chat_id")
        buyer_username = params.get("buyer_username")
        escrow_id = params.get("escrow_id")
        buyer_user_id = params.get("buyer_user_id")
        if chat_id and buyer_username and escrow_id and buyer_user_id:
            try:
                from pyrogram.types import ChatPrivileges
                privileges = ChatPrivileges(
                    can_manage_chat=True,
                    can_post_messages=True,
                    can_edit_messages=True,
                    can_delete_messages=True,
                    can_invite_users=True,
                    can_restrict_members=True,
                    can_pin_messages=True,
                    can_promote_members=True,
                    can_change_info=True,
                    can_manage_video_chats=True
                )
                await client.promote_chat_member(
                    chat_id=chat_id,
                    user_id=buyer_username,
                    privileges=privileges
                )
                
                # Update escrow trade status to completed
                def complete_db():
                    conn = db.get_connection()
                    try:
                        with conn:
                            if not conn.in_transaction:
                                conn.execute("BEGIN IMMEDIATE")
                            conn.execute(
                                "UPDATE escrow_trades SET buyer_id = ?, status = 'completed', completed_at = unixepoch() WHERE id = ?",
                                (buyer_user_id, escrow_id)
                            )
                    except Exception as e:
                        logger.error("DB error in complete_db: %s", e)
                await asyncio.to_thread(complete_db)
                
                # Userbot leaves the channel
                await client.leave_chat(chat_id)
                logger.info("Successfully transferred channel %s to buyer %s in escrow #%d and left channel", chat_id, buyer_username, escrow_id)
            except Exception as e:
                logger.error("Failed to transfer channel %s to buyer %s: %s", chat_id, buyer_username, e)

    elif action_type == "leave_channel":
        chat_id = params.get("chat_id")
        if chat_id:
            try:
                await client.leave_chat(chat_id)
                logger.info("Userbot left channel %s", chat_id)
            except Exception as e:
                logger.error("Userbot failed to leave channel %s: %s", chat_id, e)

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

    if action_type in ("send_gift", "forward_gift", "transfer_gift", "transfer_channel"):
        if not _check_withdrawal_limit(user_id):
            logger.warning("User %d: withdrawal limit exceeded", user_id)
            return False
        _record_withdrawal(user_id)

    # queue.Queue.put_nowait is thread-safe — safe to call from Pyrogram's thread
    _action_queue.put_nowait((action_type, params, user_id))
    return True


async def start_worker():
    """Start the queue worker task."""
    global _worker_task, _worker_loop
    if _worker_task is None or _worker_task.done():
        _worker_loop = asyncio.get_event_loop()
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


# ── Stars chargeback watcher ───────────────────────────────────────
# Telegram charges the sender a Stars fee when they transfer a gift to the
# relay account. If the sender then charges that payment back (reversing it
# while keeping/reclaiming the gift on the marketplace), it shows up as a
# refunded inbound StarsTransaction on the relay's own balance. We poll for
# those and auto-ban the offending account.

_refund_watcher_task: Optional[asyncio.Task] = None


async def _check_stars_refunds_once():
    client = get_client()
    if not client:
        return

    from pyrogram.raw import functions, types as raw_types

    try:
        result = await client.invoke(
            functions.payments.GetStarsTransactions(
                peer=raw_types.InputPeerSelf(),
                offset="",
                limit=50,
                inbound=True,
                refund=True,
            )
        )
    except Exception as e:
        logger.debug("Stars refund poll failed (non-fatal): %s", e)
        return

    users_by_id = {u.id: u for u in getattr(result, "users", [])}

    for tx in getattr(result, "history", []):
        if not getattr(tx, "refund", False):
            continue

        amount = getattr(getattr(tx, "amount", None), "amount", None)
        if amount != config.GIFT_TRANSFER_COMMISSION_STARS:
            continue

        tx_id = getattr(tx, "id", None)
        if not tx_id:
            continue

        if await asyncio.to_thread(db.is_stars_refund_processed, tx_id):
            continue

        peer = getattr(tx, "peer", None)
        sender_telegram_id = None
        sender_peer = getattr(peer, "peer", None)
        if isinstance(sender_peer, raw_types.PeerUser):
            sender_telegram_id = sender_peer.user_id
        elif sender_peer and getattr(sender_peer, "user_id", None):
            sender_telegram_id = sender_peer.user_id

        await asyncio.to_thread(db.record_stars_refund, tx_id, sender_telegram_id, amount)

        if not sender_telegram_id:
            continue

        app_user = await asyncio.to_thread(db.get_user_by_telegram_id, sender_telegram_id)
        if not app_user or app_user.get("is_banned"):
            continue

        tg_user = users_by_id.get(sender_telegram_id)
        username = getattr(tg_user, "username", None) if tg_user else app_user.get("username")

        reason = (
            f"Чарджбек комиссии за передачу подарка релееру "
            f"({config.GIFT_TRANSFER_COMMISSION_STARS} Stars, tx {tx_id}) — "
            f"возврат подарка себе с маркета"
        )
        logger.warning(
            "Auto-ban: user tg=%d (app id %d) reversed gift-transfer commission, tx=%s",
            sender_telegram_id, app_user["id"], tx_id,
        )
        await asyncio.to_thread(db.ban_user, app_user["id"], 0, reason)

        handle = f"@{username}" if username else f"id{sender_telegram_id}"
        shame_text = (
            "🚫 ДОСКА ПОЗОРА (АВТО-БАН)\n\n"
            f"Пользователь: {handle} (tg_id: {sender_telegram_id})\n"
            f"Причина: {reason}\n\n"
            "Чарджбек комиссии за передачу подарка с возвратом подарка "
            "себе на маркете — мошенничество. Аккаунт заблокирован навсегда."
        )
        enqueue("send_message", {"chat_id": config.WALL_OF_SHAME_CHAT_ID, "text": shame_text}, 0)


async def stars_refund_watcher():
    """Periodically poll the relay's Stars balance for chargeback fraud."""
    logger.info("Stars refund watcher started (interval=%ds)", config.STARS_REFUND_POLL_INTERVAL)
    while True:
        try:
            await _check_stars_refunds_once()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Stars refund watcher iteration failed")
        await asyncio.sleep(config.STARS_REFUND_POLL_INTERVAL)


async def start_refund_watcher():
    global _refund_watcher_task
    if _refund_watcher_task is None or _refund_watcher_task.done():
        _refund_watcher_task = asyncio.create_task(stars_refund_watcher())
        logger.info("Stars refund watcher task scheduled")


async def stop_refund_watcher():
    global _refund_watcher_task
    if _refund_watcher_task and not _refund_watcher_task.done():
        _refund_watcher_task.cancel()
        try:
            await _refund_watcher_task
        except asyncio.CancelledError:
            pass
        _refund_watcher_task = None
        logger.info("Stars refund watcher stopped")


def clear_queue():
    """Clear all pending actions (used by emergency stop)."""
    cleared = 0
    while not _action_queue.empty():
        try:
            _action_queue.get_nowait()
            _action_queue.task_done()
            cleared += 1
        except queue.Empty:
            break
    logger.info("Relay queue cleared: %d items removed", cleared)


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


async def resolve_chat_id(chat_username: str) -> Optional[int]:
    """Resolve username to a chat ID using the Pyrogram client."""
    client = get_client()
    if not client:
        return None
    try:
        chat = await client.get_chat(chat_username)
        return chat.id
    except Exception as e:
        logger.error("Failed to resolve chat %s: %s", chat_username, e)
        return None


async def check_channel_privileges(
    channel_username: str, seller_telegram_id: int
) -> tuple[bool, Optional[int], Optional[str]]:
    """
    Resolves the channel username and checks if:
    1. The chat is a channel.
    2. The userbot has admin privileges (especially can_promote_members).
    3. The seller is the owner/creator of the channel.
    Returns (has_privileges, channel_id, error_message).
    """
    client = get_client()
    if not client:
        return False, None, "Relay client not running"
    try:
        chat = await client.get_chat(channel_username)
        chat_type = str(chat.type).lower()
        if "channel" not in chat_type and "supergroup" not in chat_type:
            return False, None, f"Chat {channel_username} is not a channel or supergroup (type: {chat_type})"

        me = await client.get_me()
        try:
            member = await client.get_chat_member(chat.id, me.id)
        except Exception as e:
            return False, chat.id, f"Userbot is not a member or admin of the channel: {e}"

        status_str = str(member.status).lower()
        has_promote = False
        if "owner" in status_str:
            has_promote = True
        elif "administrator" in status_str:
            privs = member.privileges
            if privs and privs.can_promote_members:
                has_promote = True

        if not has_promote:
            return False, chat.id, "Userbot lacks 'can_promote_members' administrator privilege"

        # Check if the seller is the owner of the channel
        is_owner = False
        from pyrogram.enums import ChatMembersFilter
        try:
            async for m in client.get_chat_members(chat.id, filter=ChatMembersFilter.ADMINISTRATORS):
                m_status = str(m.status).lower()
                if "owner" in m_status:
                    if m.user and m.user.id == seller_telegram_id:
                        is_owner = True
                    break
        except Exception as admin_err:
            logger.error("Could not fetch administrators for %s: %s", channel_username, admin_err)

        if not is_owner:
            # If the userbot itself is the owner, we can allow it (it means ownership was already transferred)
            if "owner" in status_str:
                is_owner = True
            else:
                return False, chat.id, f"Seller (TG ID: {seller_telegram_id}) is not the owner/creator of this channel"

        return True, chat.id, None

    except Exception as e:
        logger.error("Error checking privileges for %s: %s", channel_username, e)
        return False, None, f"Error: {e}"


# ── Raw Update Handler Registration ────────────────────────────────
def register_handlers(client: Client):
    """Register update handlers on the Pyrogram client."""

    @client.on_raw_update()
    async def raw_update_handler(client, update, users, chats):
        from pyrogram.raw import types as raw_types
        from .gift_handler import handle_incoming_gift as _h

        # Debug: log every incoming raw update type to diagnose missed gifts
        update_type = type(update).__name__
        if isinstance(update, (raw_types.UpdateNewMessage, raw_types.UpdateNewChannelMessage)):
            msg = update.message
            msg_type = type(msg).__name__
            action = getattr(msg, "action", None)
            action_type = type(action).__name__ if action else "None"
            logger.info(
                "RAW update=%s msg_type=%s action=%s msg_id=%s",
                update_type, msg_type, action_type, getattr(msg, "id", "?"),
            )
            if isinstance(action, (
                raw_types.MessageActionStarGift,
                raw_types.MessageActionStarGiftUnique,
            )):
                try:
                    await _h(client, msg, users, chats)
                except Exception:
                    logger.exception(
                        "handle_incoming_gift failed for msg_id=%s",
                        getattr(msg, "id", "?"),
                    )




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
    gift = await asyncio.to_thread(db.get_gift, gift_db_id)
    if not gift:
        logger.error("Gift %d not found", gift_db_id)
        return False

    tg_id = gift["telegram_message_id"]
    if not tg_id:
        logger.error("Gift %d has no telegram_message_id", gift_db_id)
        return False

    # Mark gift as sending (intermediate state atomically)
    success = await asyncio.to_thread(db.mark_gift_sending, gift_db_id, owner_user_id)
    if not success:
        logger.error("Gift %d cannot be sent (not owned, not active, or already sending/sold)", gift_db_id)
        return False

    enqueue("transfer_gift", {
        "gift_db_id": gift_db_id,
        "to_username": to_username,
        "message_id": tg_id,
    }, owner_user_id)
    return True