"""
Logic for handling incoming Telegram StarGifts and updating the app database.
Separated from relay.py to keep concerns clean.
"""

import json
import logging
from typing import Optional

from pyrogram.raw import types as raw_types

from . import database as db
from .relay import enqueue

logger = logging.getLogger(__name__)


async def handle_incoming_gift(client, msg, users, chats):
    """
    Handle an incoming StarGift message received by the relay userbot.

    Flow:
    1. Extract sender telegram_id from message.from_id
    2. Find or create user in app DB
    3. Parse StarGift details from message.action.gift
    4. Deduplicate: check if gift with this message_id already exists
    5. Save gift record in DB (owner = sender)
    6. Log transaction
    7. Send confirmation reply via relay queue
    """
    action: raw_types.MessageActionStarGift = msg.action
    message_id = msg.id

    # ── Determine sender ─────────────────────────────────────
    sender_peer = getattr(msg, "from_id", None) or msg.peer_id
    sender_id = None
    if isinstance(sender_peer, raw_types.PeerUser):
        sender_id = sender_peer.user_id

    if not sender_id:
        logger.warning(
            "Cannot determine sender for gift msg=%d", message_id
        )
        return

    # ── Check sender is registered in the app ─────────────────
    sender_user = db.get_user_by_telegram_id(sender_id)
    if not sender_user:
        logger.info(
            "Gift from unregistered user %d — sending invite", sender_id
        )
        inviter_text = (
            "🎁 Благодарим за подарок!\n\n"
            "Чтобы зачислить его на баланс в приложении, "
            "откройте мини-приложение и авторизуйтесь.\n"
        )
        enqueue(
            "send_message",
            {"chat_id": sender_id, "text": inviter_text},
            0,
        )
        return

    # ── Parse gift details ────────────────────────────────────
    gift: raw_types.StarGift = action.gift

    gift_id = getattr(gift, "id", 0)
    stars_amount = getattr(gift, "stars", None)
    convert_stars = getattr(gift, "convert_stars", None)
    upgrade_stars = getattr(gift, "upgrade_stars", None)
    is_limited = getattr(gift, "limited", False)
    limited_per_user_flag = getattr(gift, "limited_per_user", False)
    is_sold_out = getattr(gift, "sold_out", False)
    title = getattr(gift, "title", None)
    name_hidden = getattr(action, "name_hidden", False)

    # Extract sticker info
    sticker = getattr(gift, "sticker", None)
    sticker_file_id: Optional[str] = None
    sticker_emoji: Optional[str] = None
    if sticker:
        sticker_file_id = getattr(sticker, "id", None)
        sticker_emoji = getattr(sticker, "emoji", None)

    # ── Deduplication ─────────────────────────────────────────
    existing_gift = db.get_connection().execute(
        "SELECT id FROM gifts WHERE telegram_message_id = ?",
        (message_id,),
    ).fetchone()

    if existing_gift:
        logger.info(
            "Duplicate gift msg=%d — skipping (gift id=%s)",
            message_id, existing_gift["id"],
        )
        return

    # ── Save gift record ──────────────────────────────────────
    metadata = {
        "gift_id": gift_id,
        "stars": stars_amount,
        "convert_stars": convert_stars,
        "is_limited": is_limited,
        "name_hidden": name_hidden,
        "sender_tg_id": sender_id,
        "message_id": message_id,
    }

    new_gift = db.add_gift(
        telegram_gift_id=gift_id,
        owner_id=sender_user["id"],
        sender_id=sender_user["id"],
        sender_name_hidden=name_hidden,
        telegram_message_id=message_id,
        sticker_file_id=sticker_file_id,
        sticker_emoji=sticker_emoji,
        stars_amount=stars_amount,
        convert_stars=convert_stars,
        upgrade_stars=upgrade_stars,
        is_limited=is_limited,
        limited_per_user=limited_per_user_flag,
        is_sold_out=is_sold_out,
        title=title,
        metadata_json=json.dumps(metadata),
    )

    # ── Transaction log ───────────────────────────────────────
    db.add_transaction(
        user_id=sender_user["id"],
        tx_type="gift_received",
        amount=str(stars_amount or 0),
        reference_id=new_gift["id"],
        metadata=metadata,
    )

    logger.info(
        "Gift #%d (stars=%s) deposited: tg=%d -> app=%d | db_id=%d",
        gift_id, stars_amount, sender_id,
        sender_user["id"], new_gift["id"],
    )

    # ── Confirmation reply via relay queue ────────────────────
    emoji_str = sticker_emoji or "🎁"
    confirm_msg = (
        f"{emoji_str} Подарок зачислен на баланс!\n"
        f"• ID подарка: {gift_id}\n"
        f"• ⭐ Стоимость: {stars_amount or '?'} Stars\n"
        f"• 📦 Статус: На балансе приложения\n\n"
        f"Откройте мини-приложение, чтобы просмотреть, "
        f"конвертировать или отправить подарок."
    )
    enqueue(
        "reply_to_message",
        {
            "chat_id": sender_id,
            "message_id": message_id,
            "text": confirm_msg,
        },
        0,
    )