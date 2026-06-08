"""
Channel Escrow module.
Handles the lifecycle: seller deposits channel -> buyer pays -> channel transferred.
"""

import logging
from typing import Optional

from . import database as db
from . import config

logger = logging.getLogger(__name__)


def create_escrow(
    seller_id: int,
    channel_id: int,
    channel_username: str,
    price_ton: str,
) -> Optional[dict]:
    """
    Create a new escrow trade record.
    Seller initiates the trade; relay will transfer channel rights.
    """
    if db.is_emergency_stop():
        logger.warning("Cannot create escrow: emergency stop active")
        return None

    conn = db.get_connection()
    conn.execute(
        "INSERT INTO escrow_trades "
        "(channel_id, channel_username, seller_id, price_ton, status) "
        "VALUES (?, ?, ?, ?, 'pending')",
        (channel_id, channel_username, seller_id, price_ton),
    )
    conn.commit()

    escrow_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    escrow = dict(
        conn.execute("SELECT * FROM escrow_trades WHERE id = ?", (escrow_id,)).fetchone()
    )
    logger.info(
        "Escrow #%d created: channel %s by seller %d for %s TON",
        escrow_id, channel_username, seller_id, price_ton,
    )
    return escrow


def fulfill_escrow(escrow_id: int, buyer_id: int) -> bool:
    """
    Mark an escrow trade as completed (after buyer pays).
    """
    conn = db.get_connection()
    cur = conn.execute(
        "UPDATE escrow_trades SET buyer_id = ?, status = 'completed', "
        "completed_at = unixepoch() WHERE id = ? AND status = 'pending'",
        (buyer_id, escrow_id),
    )
    conn.commit()
    if cur.rowcount > 0:
        logger.info("Escrow #%d completed (buyer=%d)", escrow_id, buyer_id)
        return True
    logger.warning("Escrow #%d not found or already completed", escrow_id)
    return False


def refund_escrow(escrow_id: int) -> bool:
    """
    Cancel and refund an escrow trade.
    """
    conn = db.get_connection()
    cur = conn.execute(
        "UPDATE escrow_trades SET status = 'refunded' "
        "WHERE id = ? AND status = 'pending'",
        (escrow_id,),
    )
    conn.commit()
    if cur.rowcount > 0:
        logger.info("Escrow #%d refunded", escrow_id)
        return True
    return False


def get_pending_escrows() -> list[dict]:
    rows = db.get_connection().execute(
        "SELECT * FROM escrow_trades WHERE status = 'pending' ORDER BY created_at ASC"
    ).fetchall()
    return [dict(r) for r in rows]


# TODO: relay actions for channel transfer:
#   - seller -> relay: transfer channel admin rights
#   - relay -> buyer: transfer channel admin rights
# Both go through relay.enqueue() with 3-5s delay and FloodWait handling.