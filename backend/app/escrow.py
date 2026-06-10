"""
Channel Escrow module.
Handles the lifecycle: seller deposits channel -> buyer pays -> channel transferred.
"""

import logging
import json
from typing import Optional
from decimal import Decimal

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
    try:
        with conn:
            if not conn.in_transaction:
                conn.execute("BEGIN IMMEDIATE")

            # Check if there is already a pending escrow for this channel ID
            existing = conn.execute(
                "SELECT id FROM escrow_trades WHERE channel_id = ? AND status = 'pending'",
                (channel_id,)
            ).fetchone()
            if existing:
                logger.warning("Escrow already pending for channel %d", channel_id)
                return None

            conn.execute(
                "INSERT INTO escrow_trades "
                "(channel_id, channel_username, seller_id, price_ton, status) "
                "VALUES (?, ?, ?, ?, 'pending')",
                (channel_id, channel_username, seller_id, price_ton),
            )
            
            escrow_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            escrow = dict(
                conn.execute("SELECT * FROM escrow_trades WHERE id = ?", (escrow_id,)).fetchone()
            )
            logger.info(
                "Escrow #%d created: channel %s by seller %d for %s TON",
                escrow_id, channel_username, seller_id, price_ton,
            )
            return escrow
    except Exception as e:
        logger.error("Failed to create escrow: %s", e)
        return None


def buy_escrow(escrow_id: int, buyer_id: int) -> bool:
    """
    Safely process payment for an escrow trade.
    Deducts TON from buyer, credits seller, updates status to 'processing',
    and logs the transactions.
    """
    if db.is_emergency_stop():
        logger.warning("Cannot buy escrow: emergency stop active")
        return False

    conn = db.get_connection()
    try:
        with conn:
            if not conn.in_transaction:
                conn.execute("BEGIN IMMEDIATE")

            # Fetch escrow
            escrow_row = conn.execute(
                "SELECT * FROM escrow_trades WHERE id = ?",
                (escrow_id,)
            ).fetchone()
            if not escrow_row:
                logger.warning("Escrow #%d not found", escrow_id)
                return False

            escrow = dict(escrow_row)
            if escrow["status"] != "pending":
                logger.warning("Escrow #%d is not pending (status: %s)", escrow_id, escrow["status"])
                return False

            seller_id = escrow["seller_id"]
            price_ton = Decimal(escrow["price_ton"])

            if buyer_id == seller_id:
                logger.warning("Buyer cannot be the seller of the escrow")
                return False

            # Check buyer balance
            buyer_row = conn.execute("SELECT balance_ton FROM users WHERE id = ?", (buyer_id,)).fetchone()
            if not buyer_row:
                return False
            buyer_bal = Decimal(buyer_row["balance_ton"] or "0")
            if buyer_bal < price_ton:
                logger.warning("Buyer #%d insufficient balance for escrow #%d", buyer_id, escrow_id)
                return False

            # Credit seller balance
            seller_row = conn.execute("SELECT balance_ton FROM users WHERE id = ?", (seller_id,)).fetchone()
            if not seller_row:
                return False
            seller_bal = Decimal(seller_row["balance_ton"] or "0")

            # Update balances
            new_buyer_bal = str(buyer_bal - price_ton)
            new_seller_bal = str(seller_bal + price_ton)

            conn.execute("UPDATE users SET balance_ton = ? WHERE id = ?", (new_buyer_bal, buyer_id))
            conn.execute("UPDATE users SET balance_ton = ? WHERE id = ?", (new_seller_bal, seller_id))

            # Log transactions
            conn.execute(
                "INSERT INTO transactions (user_id, type, amount, reference_id, metadata_json) "
                "VALUES (?, 'escrow_buy', ?, ?, ?)",
                (buyer_id, f"-{price_ton}", escrow_id, json.dumps({"channel_username": escrow["channel_username"]}))
            )
            conn.execute(
                "INSERT INTO transactions (user_id, type, amount, reference_id, metadata_json) "
                "VALUES (?, 'escrow_sell', ?, ?, ?)",
                (seller_id, f"+{price_ton}", escrow_id, json.dumps({"channel_username": escrow["channel_username"]}))
            )

            # Update escrow status to 'processing'
            conn.execute(
                "UPDATE escrow_trades SET buyer_id = ?, status = 'processing' WHERE id = ?",
                (buyer_id, escrow_id)
            )

            logger.info("Escrow #%d paid: buyer #%d paid seller #%d price %s TON", escrow_id, buyer_id, seller_id, price_ton)
            return True

    except Exception as e:
        logger.error("Error processing escrow purchase: %s", e)
        return False


def cancel_escrow(escrow_id: int, user_id: int, is_admin: bool) -> tuple[bool, Optional[str], Optional[dict]]:
    """
    Cancel (and optionally refund) an escrow.
    Returns (success, error_message, escrow_dict).
    """
    conn = db.get_connection()
    try:
        with conn:
            if not conn.in_transaction:
                conn.execute("BEGIN IMMEDIATE")

            escrow_row = conn.execute("SELECT * FROM escrow_trades WHERE id = ?", (escrow_id,)).fetchone()
            if not escrow_row:
                return False, "Escrow not found", None

            escrow = dict(escrow_row)
            status = escrow["status"]

            if status == "completed":
                return False, "Cannot cancel a completed escrow trade", None
            if status in ("cancelled", "refunded"):
                return False, "Escrow is already cancelled or refunded", None

            # If pending, either the seller or admin can cancel
            if status == "pending":
                if escrow["seller_id"] != user_id and not is_admin:
                    return False, "Not authorized to cancel this escrow", None

                conn.execute(
                    "UPDATE escrow_trades SET status = 'cancelled' WHERE id = ?",
                    (escrow_id,)
                )
                escrow["status"] = "cancelled"
                return True, None, escrow

            # If processing, only admin can cancel/refund
            if status == "processing":
                if not is_admin:
                    return False, "Only admins can cancel a processing escrow trade", None

                # Refund buyer from seller balance
                buyer_id = escrow["buyer_id"]
                seller_id = escrow["seller_id"]
                price_ton = Decimal(escrow["price_ton"])

                # Deduct seller
                seller_row = conn.execute("SELECT balance_ton FROM users WHERE id = ?", (seller_id,)).fetchone()
                if not seller_row:
                    return False, "Seller not found", None
                seller_bal = Decimal(seller_row["balance_ton"] or "0")

                new_seller_bal = str(seller_bal - price_ton)
                conn.execute("UPDATE users SET balance_ton = ? WHERE id = ?", (new_seller_bal, seller_id))

                # Credit buyer
                buyer_row = conn.execute("SELECT balance_ton FROM users WHERE id = ?", (buyer_id,)).fetchone()
                if not buyer_row:
                    return False, "Buyer not found", None
                buyer_bal = Decimal(buyer_row["balance_ton"] or "0")
                new_buyer_bal = str(buyer_bal + price_ton)
                conn.execute("UPDATE users SET balance_ton = ? WHERE id = ?", (new_buyer_bal, buyer_id))

                # Log refund transactions
                conn.execute(
                    "INSERT INTO transactions (user_id, type, amount, reference_id, metadata_json) "
                    "VALUES (?, 'escrow_refund_buyer', ?, ?, ?)",
                    (buyer_id, f"+{price_ton}", escrow_id, json.dumps({"channel_username": escrow["channel_username"]}))
                )
                conn.execute(
                    "INSERT INTO transactions (user_id, type, amount, reference_id, metadata_json) "
                    "VALUES (?, 'escrow_refund_seller', ?, ?, ?)",
                    (seller_id, f"-{price_ton}", escrow_id, json.dumps({"channel_username": escrow["channel_username"]}))
                )

                conn.execute(
                    "UPDATE escrow_trades SET status = 'refunded' WHERE id = ?",
                    (escrow_id,)
                )
                escrow["status"] = "refunded"
                return True, None, escrow

            return False, "Invalid escrow status", None

    except Exception as e:
        logger.error("Error cancelling escrow: %s", e)
        return False, f"Database error: {e}", None


def get_pending_escrows() -> list[dict]:
    rows = db.get_connection().execute(
        "SELECT * FROM escrow_trades WHERE status = 'pending' ORDER BY created_at ASC"
    ).fetchall()
    return [dict(r) for r in rows]


def get_user_escrows(user_id: int) -> list[dict]:
    """Retrieve all escrows where user is seller or buyer."""
    rows = db.get_connection().execute(
        "SELECT * FROM escrow_trades WHERE seller_id = ? OR buyer_id = ? ORDER BY created_at DESC",
        (user_id, user_id)
    ).fetchall()
    return [dict(r) for r in rows]