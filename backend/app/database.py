"""
SQLite database setup with WAL mode and migration.
"""

import sqlite3
import time
import json
import logging
import threading
from pathlib import Path
from typing import Optional
from decimal import Decimal

from . import config

logger = logging.getLogger(__name__)

# ── Thread-local connections for thread safety ────────────────────
_local = threading.local()


def get_connection() -> sqlite3.Connection:
    """Get or create the thread-local database connection."""
    if not hasattr(_local, "conn") or _local.conn is None:
        db_path: Path = config.DB_PATH
        logger.info("Opening thread-local database connection: %s", db_path)
        conn = sqlite3.connect(
            str(db_path),
            timeout=10,
            isolation_level="IMMEDIATE",
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA busy_timeout=5000")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA cache_size=-8000")  # 8 MB cache
        _local.conn = conn
    return _local.conn


# ── Migration ──────────────────────────────────────────────────────

SCHEMA_VERSION = 1

SCHEMA_SQL = """
-- System settings (key/value)
CREATE TABLE IF NOT EXISTS system_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- Users of the mini app
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    telegram_id BIGINT UNIQUE NOT NULL,
    username TEXT,
    first_name TEXT,
    last_name TEXT,
    language_code TEXT DEFAULT 'en',
    is_admin INTEGER DEFAULT 0,
    balance_ton TEXT DEFAULT '0',
    commission_discount_until INTEGER,
    discount_rate REAL DEFAULT 1.0,
    created_at INTEGER DEFAULT (unixepoch()),
    updated_at INTEGER DEFAULT (unixepoch())
);

-- Off-chain Telegram Gifts stored in the app
CREATE TABLE IF NOT EXISTS gifts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    telegram_gift_id BIGINT NOT NULL,
    owner_id INTEGER NOT NULL REFERENCES users(id),
    sender_id INTEGER REFERENCES users(id),
    sender_name_hidden INTEGER DEFAULT 0,
    telegram_message_id INTEGER,
    sticker_file_id TEXT,
    sticker_emoji TEXT,
    stars_amount BIGINT,
    convert_stars BIGINT,
    upgrade_stars BIGINT,
    is_limited INTEGER DEFAULT 0,
    limited_per_user INTEGER DEFAULT 0,
    is_sold_out INTEGER DEFAULT 0,
    title TEXT,
    metadata_json TEXT,
    status TEXT DEFAULT 'active',
    created_at INTEGER DEFAULT (unixepoch()),
    FOREIGN KEY (owner_id) REFERENCES users(id),
    FOREIGN KEY (sender_id) REFERENCES users(id)
);
CREATE INDEX IF NOT EXISTS idx_gifts_owner ON gifts(owner_id);
CREATE INDEX IF NOT EXISTS idx_gifts_status ON gifts(status);

-- All financial transactions
CREATE TABLE IF NOT EXISTS transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    type TEXT NOT NULL,
    reference_id INTEGER,
    amount TEXT,
    metadata_json TEXT,
    created_at INTEGER DEFAULT (unixepoch()),
    FOREIGN KEY (user_id) REFERENCES users(id)
);
CREATE INDEX IF NOT EXISTS idx_tx_user ON transactions(user_id);
CREATE INDEX IF NOT EXISTS idx_tx_type ON transactions(type);

-- Escrow trades (channel marketplace)
CREATE TABLE IF NOT EXISTS escrow_trades (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    channel_id BIGINT,
    channel_username TEXT,
    seller_id INTEGER REFERENCES users(id),
    buyer_id INTEGER REFERENCES users(id),
    price_ton TEXT,
    status TEXT DEFAULT 'pending',
    created_at INTEGER DEFAULT (unixepoch()),
    completed_at INTEGER,
    FOREIGN KEY (seller_id) REFERENCES users(id),
    FOREIGN KEY (buyer_id) REFERENCES users(id)
);

-- Audit log for admin actions
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    admin_id INTEGER REFERENCES users(id),
    action TEXT NOT NULL,
    details_json TEXT,
    created_at INTEGER DEFAULT (unixepoch()),
    FOREIGN KEY (admin_id) REFERENCES users(id)
);

-- Schema version tracking
CREATE TABLE IF NOT EXISTS schema_version (
    version INTEGER PRIMARY KEY,
    applied_at INTEGER NOT NULL
);
"""


def migrate():
    """Run all pending migrations."""
    conn = get_connection()
    existing_version = 0
    try:
        row = conn.execute(
            "SELECT MAX(version) FROM schema_version"
        ).fetchone()
        if row and row[0]:
            existing_version = row[0]
    except sqlite3.OperationalError:
        pass

    if existing_version < 1:
        logger.info("Running schema migration v1 …")
        conn.executescript(SCHEMA_SQL)
        conn.execute(
            "INSERT INTO schema_version (version, applied_at) VALUES (?, ?)",
            (1, int(time.time())),
        )
        conn.commit()
        logger.info("Schema migration v1 complete.")

    if existing_version < 2:
        logger.info("Running schema migration v2 (Marketplace & Auctions) …")
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS marketplace_listings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            gift_id INTEGER NOT NULL REFERENCES gifts(id),
            seller_id INTEGER NOT NULL REFERENCES users(id),
            price_ton TEXT NOT NULL,
            status TEXT DEFAULT 'active',
            created_at INTEGER DEFAULT (unixepoch())
        );
        CREATE TABLE IF NOT EXISTS auctions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            gift_id INTEGER NOT NULL REFERENCES gifts(id),
            seller_id INTEGER NOT NULL REFERENCES users(id),
            min_bid_ton TEXT NOT NULL,
            highest_bid_ton TEXT,
            highest_bidder_id INTEGER REFERENCES users(id),
            expires_at INTEGER NOT NULL,
            status TEXT DEFAULT 'active',
            created_at INTEGER DEFAULT (unixepoch())
        );
        CREATE TABLE IF NOT EXISTS auction_bids (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            auction_id INTEGER NOT NULL REFERENCES auctions(id),
            bidder_id INTEGER NOT NULL REFERENCES users(id),
            amount_ton TEXT NOT NULL,
            created_at INTEGER DEFAULT (unixepoch())
        );
        """)
        conn.execute(
            "INSERT OR REPLACE INTO schema_version (version, applied_at) VALUES (?, ?)",
            (2, int(time.time())),
        )
        conn.commit()
        logger.info("Schema migration v2 complete.")

    if existing_version < 3:
        logger.info("Running schema migration v3 (On-chain Wallet integration) …")
        try:
            conn.execute("ALTER TABLE users ADD COLUMN onchain_wallet_address TEXT")
        except sqlite3.OperationalError:
            pass
        try:
            conn.execute("ALTER TABLE users ADD COLUMN onchain_balance_ton TEXT DEFAULT '10.0'")
        except sqlite3.OperationalError:
            pass
        try:
            conn.execute("ALTER TABLE users ADD COLUMN onchain_mnemonic TEXT")
        except sqlite3.OperationalError:
            pass
        conn.execute(
            "INSERT OR REPLACE INTO schema_version (version, applied_at) VALUES (?, ?)",
            (3, int(time.time())),
        )
        conn.commit()
        logger.info("Schema migration v3 complete.")

    if existing_version < 4:
        logger.info("Running schema migration v4 (chargeback ban flags) …")
        for stmt in (
            "ALTER TABLE users ADD COLUMN is_banned INTEGER DEFAULT 0",
            "ALTER TABLE users ADD COLUMN ban_reason TEXT",
            "ALTER TABLE users ADD COLUMN banned_at INTEGER",
        ):
            try:
                conn.execute(stmt)
            except sqlite3.OperationalError:
                pass
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS processed_stars_refunds (
            transaction_id TEXT PRIMARY KEY,
            telegram_id BIGINT,
            amount INTEGER,
            processed_at INTEGER DEFAULT (unixepoch())
        );
        """)
        conn.execute(
            "INSERT OR REPLACE INTO schema_version (version, applied_at) VALUES (?, ?)",
            (4, int(time.time())),
        )
        conn.commit()
        logger.info("Schema migration v4 complete.")

    if existing_version < 5:
        logger.info("Running schema migration v5 (TonConnect wallet connections) …")
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS wallet_connections (
            user_id BIGINT PRIMARY KEY,
            ton_address TEXT NOT NULL,
            public_key TEXT NOT NULL,
            network TEXT,
            connected_at INTEGER DEFAULT (unixepoch()),
            FOREIGN KEY (user_id) REFERENCES users(id)
        );
        """)
        conn.execute(
            "INSERT OR REPLACE INTO schema_version (version, applied_at) VALUES (?, ?)",
            (5, int(time.time())),
        )
        conn.commit()
        logger.info("Schema migration v5 complete.")

    # Insert default settings
    defaults = [
        ("emergency_stop", "false"),
        ("gifts_paused", "false"),
        ("marketplace_paused", "false"),
        ("greetings_paused", "false"),
        ("schema_version", str(max(existing_version, 2))),
    ]
    for key, value in defaults:
        conn.execute(
            "INSERT OR IGNORE INTO system_settings (key, value) VALUES (?, ?)",
            (key, value),
        )
    conn.commit()


# ── Helper: dict-fetch ─────────────────────────────────────────────
def row_to_dict(row: Optional[sqlite3.Row]) -> Optional[dict]:
    """Convert sqlite3.Row to dict, or return None."""
    if row is None:
        return None
    return dict(row)


def rows_to_dicts(rows: list[sqlite3.Row]) -> list[dict]:
    """Convert list of sqlite3.Row to list of dict."""
    return [dict(r) for r in rows]


# ── User helpers ───────────────────────────────────────────────────
def get_or_create_user(telegram_id: int, **kwargs) -> dict:
    """Find user by telegram_id or create; return user dict with on-chain wallet info."""
    conn = get_connection()
    try:
        with conn:
            if not conn.in_transaction:
                conn.execute("BEGIN IMMEDIATE")
            row = conn.execute(
                "SELECT * FROM users WHERE telegram_id = ?", (telegram_id,)
            ).fetchone()

            if row:
                user_dict = dict(row)
                # Ensure wallet and mnemonic are populated for existing user
                if not user_dict.get("onchain_wallet_address") or not user_dict.get("onchain_mnemonic"):
                    from . import wallet
                    addr = wallet.derive_ton_address(user_dict["id"])
                    mnemonic = wallet.generate_mnemonic_for_user(user_dict["id"])
                    conn.execute(
                        "UPDATE users SET onchain_wallet_address = ?, onchain_mnemonic = ? WHERE id = ?",
                        (addr, mnemonic, user_dict["id"])
                    )
                    user_dict["onchain_wallet_address"] = addr
                    user_dict["onchain_mnemonic"] = mnemonic

                update_fields = []
                params = []
                for key in ("username", "first_name", "last_name", "language_code"):
                    val = kwargs.get(key)
                    if val is not None and str(val) != str(user_dict[key]):
                        update_fields.append(f"{key} = ?")
                        params.append(val)
                if update_fields:
                    params.append(telegram_id)
                    conn.execute(
                        "UPDATE users SET " + ", ".join(update_fields) + ", updated_at = unixepoch() WHERE telegram_id = ?",
                        params,
                    )
                    # Reload
                    row = conn.execute("SELECT * FROM users WHERE telegram_id = ?", (telegram_id,)).fetchone()
                    user_dict = dict(row)
                return user_dict

            conn.execute(
                "INSERT INTO users (telegram_id, username, first_name, last_name, language_code) "
                "VALUES (?, ?, ?, ?, ?)",
                (
                    telegram_id,
                    kwargs.get("username", ""),
                    kwargs.get("first_name", ""),
                    kwargs.get("last_name", ""),
                    kwargs.get("language_code", "en"),
                ),
            )
            row = conn.execute(
                "SELECT * FROM users WHERE telegram_id = ?", (telegram_id,)
            ).fetchone()
            user_dict = dict(row)

            # Populate wallet and mnemonic for new user
            from . import wallet
            addr = wallet.derive_ton_address(user_dict["id"])
            mnemonic = wallet.generate_mnemonic_for_user(user_dict["id"])
            conn.execute(
                "UPDATE users SET onchain_wallet_address = ?, onchain_mnemonic = ? WHERE id = ?",
                (addr, mnemonic, user_dict["id"])
            )
            user_dict["onchain_wallet_address"] = addr
            user_dict["onchain_mnemonic"] = mnemonic
            return user_dict
    except Exception as e:
        logger.error("Transaction error in get_or_create_user: %s", e)
        raise e


def get_user_by_id(user_id: int) -> Optional[dict]:
    row = get_connection().execute(
        "SELECT * FROM users WHERE id = ?", (user_id,)
    ).fetchone()
    return row_to_dict(row)


def get_user_by_telegram_id(tg_id: int) -> Optional[dict]:
    row = get_connection().execute(
        "SELECT * FROM users WHERE telegram_id = ?", (tg_id,)
    ).fetchone()
    return row_to_dict(row)


# ── Gift helpers ───────────────────────────────────────────────────
def add_gift(
    telegram_gift_id: int,
    owner_id: int,
    sender_id: Optional[int] = None,
    sender_name_hidden: bool = False,
    telegram_message_id: Optional[int] = None,
    sticker_file_id: Optional[str] = None,
    sticker_emoji: Optional[str] = None,
    stars_amount: Optional[int] = None,
    convert_stars: Optional[int] = None,
    upgrade_stars: Optional[int] = None,
    is_limited: bool = False,
    limited_per_user: bool = False,
    is_sold_out: bool = False,
    title: Optional[str] = None,
    metadata_json: Optional[str] = None,
) -> dict:
    """Insert a new gift record and return it."""
    conn = get_connection()
    conn.execute(
        """INSERT INTO gifts
           (telegram_gift_id, owner_id, sender_id, sender_name_hidden,
            telegram_message_id, sticker_file_id, sticker_emoji,
            stars_amount, convert_stars, upgrade_stars,
            is_limited, limited_per_user, is_sold_out,
            title, metadata_json, status)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active')""",
        (
            telegram_gift_id, owner_id, sender_id,
            int(sender_name_hidden),
            telegram_message_id, sticker_file_id, sticker_emoji,
            stars_amount, convert_stars, upgrade_stars,
            int(is_limited), int(limited_per_user), int(is_sold_out),
            title, metadata_json,
        ),
    )
    conn.commit()
    gift_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    return dict(
        conn.execute("SELECT * FROM gifts WHERE id = ?", (gift_id,)).fetchone()
    )


def get_user_gifts(user_id: int, status: str = "active") -> list[dict]:
    rows = get_connection().execute(
        "SELECT * FROM gifts WHERE owner_id = ? AND status = ? ORDER BY created_at DESC",
        (user_id, status),
    ).fetchall()
    return rows_to_dicts(rows)


def get_gift(gift_id: int) -> Optional[dict]:
    row = get_connection().execute(
        "SELECT * FROM gifts WHERE id = ?", (gift_id,)
    ).fetchone()
    return row_to_dict(row)


def update_gift_status(gift_id: int, status: str) -> bool:
    """Update status of a gift."""
    conn = get_connection()
    cur = conn.execute(
        "UPDATE gifts SET status = ? WHERE id = ?",
        (status, gift_id),
    )
    conn.commit()
    return cur.rowcount > 0


def mark_gift_sending(gift_id: int, owner_id: int) -> bool:
    """Atomic status update from active to sending, with owner validation."""
    conn = get_connection()
    try:
        with conn:
            if not conn.in_transaction:
                conn.execute("BEGIN IMMEDIATE")
            gift = conn.execute(
                "SELECT owner_id, status, telegram_message_id FROM gifts WHERE id = ?",
                (gift_id,)
            ).fetchone()
            if not gift or gift["owner_id"] != owner_id or gift["status"] != "active" or not gift["telegram_message_id"]:
                return False
            conn.execute("UPDATE gifts SET status = 'sending' WHERE id = ?", (gift_id,))
            return True
    except Exception as e:
        logger.error("Transaction error in mark_gift_sending: %s", e)
        return False


# ── Transaction helpers ────────────────────────────────────────────
def add_transaction(
    user_id: int,
    tx_type: str,
    amount: str = "0",
    reference_id: Optional[int] = None,
    metadata: Optional[dict] = None,
) -> dict:
    conn = get_connection()
    conn.execute(
        "INSERT INTO transactions (user_id, type, amount, reference_id, metadata_json) "
        "VALUES (?, ?, ?, ?, ?)",
        (user_id, tx_type, amount, reference_id, json.dumps(metadata or {})),
    )
    conn.commit()
    tx_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    return dict(
        conn.execute(
            "SELECT * FROM transactions WHERE id = ?", (tx_id,)
        ).fetchone()
    )


def get_user_transactions(user_id: int, limit: int = 50) -> list[dict]:
    rows = get_connection().execute(
        "SELECT * FROM transactions WHERE user_id = ? "
        "ORDER BY created_at DESC LIMIT ?",
        (user_id, limit),
    ).fetchall()
    return rows_to_dicts(rows)


# ── System settings ────────────────────────────────────────────────
def get_setting(key: str, default: str = "") -> str:
    row = get_connection().execute(
        "SELECT value FROM system_settings WHERE key = ?", (key,)
    ).fetchone()
    return row[0] if row else default


def set_setting(key: str, value: str):
    conn = get_connection()
    conn.execute(
        "INSERT OR REPLACE INTO system_settings (key, value) VALUES (?, ?)",
        (key, value),
    )
    conn.commit()


def is_emergency_stop() -> bool:
    return get_setting("emergency_stop", "false").lower() == "true"


# ── Audit log ──────────────────────────────────────────────────────
def add_audit_log(admin_id: int, action: str, details: Optional[dict] = None):
    conn = get_connection()
    conn.execute(
        "INSERT INTO audit_log (admin_id, action, details_json) VALUES (?, ?, ?)",
        (admin_id, action, json.dumps(details or {})),
    )
    conn.commit()


# ── Bans (chargeback / fraud) ──────────────────────────────────────
def ban_user(user_id: int, admin_id: int, reason: str) -> Optional[dict]:
    """
    Ban a user (e.g. for reversing the Stars transfer-commission payment via
    chargeback after receiving a gift through the relay) and record an audit
    log entry. Idempotent — banning an already-banned user is a no-op that
    still returns the user record so callers can post to the Wall of Shame.
    """
    conn = get_connection()
    try:
        with conn:
            if not conn.in_transaction:
                conn.execute("BEGIN IMMEDIATE")

            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            if not row:
                return None
            user = dict(row)

            if not user["is_banned"]:
                conn.execute(
                    "UPDATE users SET is_banned = 1, ban_reason = ?, banned_at = unixepoch() WHERE id = ?",
                    (reason, user_id),
                )
                conn.execute(
                    "INSERT INTO audit_log (admin_id, action, details_json) VALUES (?, ?, ?)",
                    (admin_id, "ban_chargeback", json.dumps({"target_user_id": user_id, "reason": reason})),
                )
                user["is_banned"] = 1
                user["ban_reason"] = reason

            return user
    except Exception as e:
        logger.error("Error banning user %d: %s", user_id, e)
        return None


# ── TonConnect wallet connections (for trading on-chain gifts) ─────
def set_wallet_connection(user_id: int, ton_address: str, public_key: str, network: Optional[str] = None) -> dict:
    conn = get_connection()
    conn.execute(
        "INSERT INTO wallet_connections (user_id, ton_address, public_key, network, connected_at) "
        "VALUES (?, ?, ?, ?, unixepoch()) "
        "ON CONFLICT(user_id) DO UPDATE SET ton_address = excluded.ton_address, "
        "public_key = excluded.public_key, network = excluded.network, connected_at = unixepoch()",
        (user_id, ton_address, public_key, network),
    )
    conn.commit()
    return row_to_dict(conn.execute(
        "SELECT * FROM wallet_connections WHERE user_id = ?", (user_id,)
    ).fetchone())


def get_wallet_connection(user_id: int) -> Optional[dict]:
    return row_to_dict(get_connection().execute(
        "SELECT * FROM wallet_connections WHERE user_id = ?", (user_id,)
    ).fetchone())


def remove_wallet_connection(user_id: int):
    conn = get_connection()
    conn.execute("DELETE FROM wallet_connections WHERE user_id = ?", (user_id,))
    conn.commit()


def is_stars_refund_processed(transaction_id: str) -> bool:
    row = get_connection().execute(
        "SELECT 1 FROM processed_stars_refunds WHERE transaction_id = ?", (transaction_id,)
    ).fetchone()
    return row is not None


def record_stars_refund(transaction_id: str, telegram_id: Optional[int], amount: int):
    conn = get_connection()
    try:
        conn.execute(
            "INSERT OR IGNORE INTO processed_stars_refunds (transaction_id, telegram_id, amount) "
            "VALUES (?, ?, ?)",
            (transaction_id, telegram_id, amount),
        )
        conn.commit()
    except Exception as e:
        logger.error("Error recording stars refund %s: %s", transaction_id, e)


# ── Balance helpers ────────────────────────────────────────────────
def deduct_balance(user_id: int, amount_ton: str) -> bool:
    """Atomic balance deduction. Returns True if successful."""
    conn = get_connection()
    try:
        with conn:
            if not conn.in_transaction:
                conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT balance_ton FROM users WHERE id = ?", (user_id,)).fetchone()
            if not row:
                return False
            current_balance = Decimal(row["balance_ton"] or "0")
            deduct_amount = Decimal(amount_ton)
            if current_balance < deduct_amount:
                return False
            new_balance = str(current_balance - deduct_amount)
            cur = conn.execute(
                "UPDATE users SET balance_ton = ? WHERE id = ?",
                (new_balance, user_id),
            )
            return cur.rowcount > 0
    except Exception as e:
        logger.error("Transaction error in deduct_balance: %s", e)
        return False


def add_balance(user_id: int, amount_ton: str):
    conn = get_connection()
    try:
        with conn:
            if not conn.in_transaction:
                conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT balance_ton FROM users WHERE id = ?", (user_id,)).fetchone()
            current_balance = Decimal(row["balance_ton"] or "0") if row else Decimal("0")
            new_balance = str(current_balance + Decimal(amount_ton))
            conn.execute(
                "UPDATE users SET balance_ton = ? WHERE id = ?",
                (new_balance, user_id),
            )
    except Exception as e:
        logger.error("Transaction error in add_balance: %s", e)


# ── Marketplace helpers ───────────────────────────────────────────
def get_marketplace_listings() -> list[dict]:
    conn = get_connection()
    rows = conn.execute("""
        SELECT m.id as listing_id, m.price_ton, m.created_at as listing_created_at,
               g.id as gift_id, g.telegram_gift_id, g.sticker_emoji, g.sticker_file_id,
               g.stars_amount, g.title, g.is_limited,
               u.id as seller_id, u.username as seller_username, u.first_name as seller_first_name
        FROM marketplace_listings m
        JOIN gifts g ON m.gift_id = g.id
        JOIN users u ON m.seller_id = u.id
        WHERE m.status = 'active'
        ORDER BY m.created_at DESC
    """).fetchall()
    return [dict(r) for r in rows]


def create_marketplace_listing(gift_id: int, seller_id: int, price_ton: str) -> Optional[dict]:
    conn = get_connection()
    try:
        with conn:
            if not conn.in_transaction:
                conn.execute("BEGIN IMMEDIATE")
            gift = conn.execute("SELECT owner_id, status, metadata_json FROM gifts WHERE id = ?", (gift_id,)).fetchone()
            if not gift or gift["owner_id"] != seller_id or gift["status"] != "active":
                return None
            
            try:
                meta = json.loads(gift["metadata_json"] or "{}")
            except Exception:
                meta = {}
            if "saved_id" not in meta:
                return None

            conn.execute("UPDATE gifts SET status = 'on_sale' WHERE id = ?", (gift_id,))
            conn.execute(
                "INSERT INTO marketplace_listings (gift_id, seller_id, price_ton) VALUES (?, ?, ?)",
                (gift_id, seller_id, price_ton)
            )
            listing_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            row = conn.execute("SELECT * FROM marketplace_listings WHERE id = ?", (listing_id,)).fetchone()
            return dict(row) if row else None
    except Exception as e:
        logger.error("Transaction error in create_marketplace_listing: %s", e)
        return None


def buy_marketplace_listing(listing_id: int, buyer_id: int) -> bool:
    conn = get_connection()
    try:
        with conn:
            if not conn.in_transaction:
                conn.execute("BEGIN IMMEDIATE")
            listing = conn.execute(
                "SELECT * FROM marketplace_listings WHERE id = ? AND status = 'active'", 
                (listing_id,)
            ).fetchone()
            if not listing:
                return False
            
            gift_id = listing["gift_id"]
            seller_id = listing["seller_id"]
            price_ton = listing["price_ton"]

            if buyer_id == seller_id:
                return False

            # Re-verify the seller still owns the gift and it is actually on sale.
            # Prevents paying a seller for a gift whose ownership changed out from
            # under an active listing (e.g. via another concurrent flow).
            gift_row = conn.execute(
                "SELECT owner_id, status FROM gifts WHERE id = ?", (gift_id,)
            ).fetchone()
            if not gift_row or gift_row["owner_id"] != seller_id or gift_row["status"] != "on_sale":
                return False

            # Deduct buyer balance
            buyer_row = conn.execute("SELECT balance_ton FROM users WHERE id = ?", (buyer_id,)).fetchone()
            if not buyer_row:
                return False
            buyer_bal = Decimal(buyer_row["balance_ton"] or "0")
            price_dec = Decimal(price_ton)
            if buyer_bal < price_dec:
                return False
            new_buyer_bal = str(buyer_bal - price_dec)
            
            # Credit seller balance
            seller_row = conn.execute("SELECT balance_ton FROM users WHERE id = ?", (seller_id,)).fetchone()
            if not seller_row:
                return False
            seller_bal = Decimal(seller_row["balance_ton"] or "0")
            new_seller_bal = str(seller_bal + price_dec)
            
            # Atomic state updates
            conn.execute("UPDATE users SET balance_ton = ? WHERE id = ?", (new_buyer_bal, buyer_id))
            conn.execute("UPDATE users SET balance_ton = ? WHERE id = ?", (new_seller_bal, seller_id))
            conn.execute("UPDATE gifts SET owner_id = ?, status = 'active' WHERE id = ?", (buyer_id, gift_id))
            conn.execute("UPDATE marketplace_listings SET status = 'sold' WHERE id = ?", (listing_id,))
            
            # Add transaction records
            conn.execute(
                "INSERT INTO transactions (user_id, type, amount, reference_id, metadata_json) VALUES (?, ?, ?, ?, ?)",
                (buyer_id, "gift_bought", f"-{price_ton}", gift_id, json.dumps({}))
            )
            conn.execute(
                "INSERT INTO transactions (user_id, type, amount, reference_id, metadata_json) VALUES (?, ?, ?, ?, ?)",
                (seller_id, "gift_sold", f"+{price_ton}", gift_id, json.dumps({}))
            )
            return True
    except Exception as e:
        logger.error("Transaction error in buy_marketplace_listing: %s", e)
        return False


# ── Auction helpers ────────────────────────────────────────────────
def get_active_auctions() -> list[dict]:
    conn = get_connection()
    rows = conn.execute("""
        SELECT a.id as auction_id, a.min_bid_ton, a.highest_bid_ton, a.expires_at, a.created_at as auction_created_at,
               g.id as gift_id, g.telegram_gift_id, g.sticker_emoji, g.sticker_file_id,
               g.stars_amount, g.title, g.is_limited,
               u.id as seller_id, u.username as seller_username, u.first_name as seller_first_name,
               hb.id as bidder_id, hb.username as bidder_username, hb.first_name as bidder_first_name
        FROM auctions a
        JOIN gifts g ON a.gift_id = g.id
        JOIN users u ON a.seller_id = u.id
        LEFT JOIN users hb ON a.highest_bidder_id = hb.id
        WHERE a.status = 'active' AND a.expires_at > unixepoch()
        ORDER BY a.expires_at ASC
    """).fetchall()
    return [dict(r) for r in rows]


def create_auction(gift_id: int, seller_id: int, min_bid_ton: str, duration_seconds: int) -> Optional[dict]:
    conn = get_connection()
    try:
        with conn:
            if not conn.in_transaction:
                conn.execute("BEGIN IMMEDIATE")
            gift = conn.execute("SELECT owner_id, status, metadata_json FROM gifts WHERE id = ?", (gift_id,)).fetchone()
            if not gift or gift["owner_id"] != seller_id or gift["status"] != "active":
                return None
            
            try:
                meta = json.loads(gift["metadata_json"] or "{}")
            except Exception:
                meta = {}
            if "saved_id" not in meta:
                return None
            
            expires_at = int(time.time()) + duration_seconds
            conn.execute("UPDATE gifts SET status = 'on_auction' WHERE id = ?", (gift_id,))
            conn.execute(
                "INSERT INTO auctions (gift_id, seller_id, min_bid_ton, expires_at) VALUES (?, ?, ?, ?)",
                (gift_id, seller_id, min_bid_ton, expires_at)
            )
            auction_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            row = conn.execute("SELECT * FROM auctions WHERE id = ?", (auction_id,)).fetchone()
            return dict(row) if row else None
    except Exception as e:
        logger.error("Transaction error in create_auction: %s", e)
        return None


def place_auction_bid(auction_id: int, bidder_id: int, bid_amount_ton: str) -> bool:
    conn = get_connection()
    try:
        with conn:
            if not conn.in_transaction:
                conn.execute("BEGIN IMMEDIATE")
            auction = conn.execute(
                "SELECT * FROM auctions WHERE id = ? AND status = 'active' AND expires_at > unixepoch()",
                (auction_id,)
            ).fetchone()
            if not auction:
                return False
                
            if bidder_id == auction["seller_id"]:
                return False

            if bidder_id == auction["highest_bidder_id"]:
                return False
                
            current_highest = Decimal(auction["highest_bid_ton"] or "0")
            min_bid = Decimal(auction["min_bid_ton"])
            new_bid = Decimal(bid_amount_ton)
            
            required_bid = max(min_bid, current_highest + Decimal("0.1"))
            if new_bid < required_bid:
                return False
                
            # Deduct new bidder's balance
            bidder_row = conn.execute("SELECT balance_ton FROM users WHERE id = ?", (bidder_id,)).fetchone()
            if not bidder_row:
                return False
            bidder_bal = Decimal(bidder_row["balance_ton"] or "0")
            if bidder_bal < new_bid:
                return False
            new_bidder_bal = str(bidder_bal - new_bid)
            conn.execute("UPDATE users SET balance_ton = ? WHERE id = ?", (new_bidder_bal, bidder_id))
            
            # Refund previous highest bidder if exists
            prev_bidder_id = auction["highest_bidder_id"]
            prev_highest_bid = auction["highest_bid_ton"]
            if prev_bidder_id and prev_highest_bid:
                prev_row = conn.execute("SELECT balance_ton FROM users WHERE id = ?", (prev_bidder_id,)).fetchone()
                if prev_row:
                    prev_bal = Decimal(prev_row["balance_ton"] or "0")
                    new_prev_bal = str(prev_bal + Decimal(prev_highest_bid))
                    conn.execute("UPDATE users SET balance_ton = ? WHERE id = ?", (new_prev_bal, prev_bidder_id))
                    conn.execute(
                        "INSERT INTO transactions (user_id, type, amount, reference_id, metadata_json) VALUES (?, ?, ?, ?, ?)",
                        (prev_bidder_id, "auction_refund", f"+{prev_highest_bid}", auction_id, json.dumps({}))
                    )
            
            # Update auction details
            conn.execute(
                "UPDATE auctions SET highest_bid_ton = ?, highest_bidder_id = ? WHERE id = ?",
                (bid_amount_ton, bidder_id, auction_id)
            )
            conn.execute(
                "INSERT INTO auction_bids (auction_id, bidder_id, amount_ton) VALUES (?, ?, ?)",
                (auction_id, bidder_id, bid_amount_ton)
            )
            conn.execute(
                "INSERT INTO transactions (user_id, type, amount, reference_id, metadata_json) VALUES (?, ?, ?, ?, ?)",
                (bidder_id, "auction_bid_placed", f"-{bid_amount_ton}", auction_id, json.dumps({}))
            )
            return True
    except Exception as e:
        logger.error("Transaction error in place_auction_bid: %s", e)
        return False


def complete_auction(auction_id: int) -> bool:
    conn = get_connection()
    try:
        with conn:
            if not conn.in_transaction:
                conn.execute("BEGIN IMMEDIATE")
            auction = conn.execute(
                "SELECT * FROM auctions WHERE id = ? AND status = 'active' AND expires_at <= ?",
                (auction_id, int(time.time()))
            ).fetchone()
            if not auction:
                return False
                
            gift_id = auction["gift_id"]
            seller_id = auction["seller_id"]
            winner_id = auction["highest_bidder_id"]
            final_price = auction["highest_bid_ton"]
            
            if not winner_id or not final_price:
                conn.execute("UPDATE gifts SET status = 'active' WHERE id = ?", (gift_id,))
                conn.execute("UPDATE auctions SET status = 'expired' WHERE id = ?", (auction_id,))
                return True
                
            # Credit seller balance
            seller_row = conn.execute("SELECT balance_ton FROM users WHERE id = ?", (seller_id,)).fetchone()
            if not seller_row:
                return False
            seller_bal = Decimal(seller_row["balance_ton"] or "0")
            new_seller_bal = str(seller_bal + Decimal(final_price))
            
            conn.execute("UPDATE users SET balance_ton = ? WHERE id = ?", (new_seller_bal, seller_id))
            conn.execute("UPDATE gifts SET owner_id = ?, status = 'active' WHERE id = ?", (winner_id, gift_id))
            conn.execute("UPDATE auctions SET status = 'completed' WHERE id = ?", (auction_id,))
            
            conn.execute(
                "INSERT INTO transactions (user_id, type, amount, reference_id, metadata_json) VALUES (?, ?, ?, ?, ?)",
                (seller_id, "auction_win_proceeds", f"+{final_price}", gift_id, json.dumps({}))
            )
            conn.execute(
                "INSERT INTO transactions (user_id, type, amount, reference_id, metadata_json) VALUES (?, ?, ?, ?, ?)",
                (winner_id, "auction_won", f"-{final_price}", gift_id, json.dumps({}))
            )
            return True
    except Exception as e:
        logger.error("Transaction error in complete_auction: %s", e)
        return False


def revert_gift_status(gift_id: int, from_status: str, to_status: str) -> bool:
    """Atomic status update of a gift from one status to another."""
    conn = get_connection()
    try:
        with conn:
            if not conn.in_transaction:
                conn.execute("BEGIN IMMEDIATE")
            gift = conn.execute("SELECT status FROM gifts WHERE id = ?", (gift_id,)).fetchone()
            if gift and gift["status"] == from_status:
                conn.execute("UPDATE gifts SET status = ? WHERE id = ?", (to_status, gift_id))
                return True
            return False
    except Exception as e:
        logger.error("Transaction error in revert_gift_status: %s", e)
        return False


def save_incoming_gift_transactional(
    telegram_gift_id: int,
    owner_id: int,
    sender_id: int,
    sender_name_hidden: bool,
    telegram_message_id: int,
    sticker_file_id: Optional[str],
    sticker_emoji: Optional[str],
    stars_amount: Optional[int],
    convert_stars: Optional[int],
    upgrade_stars: Optional[int],
    is_limited: bool,
    limited_per_user: bool,
    is_sold_out: bool,
    title: Optional[str],
    metadata: dict,
) -> Optional[dict]:
    """Atomic deduplication and saving of incoming gift."""
    conn = get_connection()
    try:
        with conn:
            if not conn.in_transaction:
                conn.execute("BEGIN IMMEDIATE")
            
            # Check if gift with this message_id from this owner/sender already exists
            existing_gift = conn.execute(
                "SELECT id FROM gifts WHERE telegram_message_id = ? AND owner_id = ?",
                (telegram_message_id, owner_id),
            ).fetchone()

            if existing_gift:
                logger.info(
                    "Duplicate gift msg=%d for owner_id=%d — skipping",
                    telegram_message_id, owner_id
                )
                return None

            conn.execute(
                """INSERT INTO gifts
                   (telegram_gift_id, owner_id, sender_id, sender_name_hidden,
                    telegram_message_id, sticker_file_id, sticker_emoji,
                    stars_amount, convert_stars, upgrade_stars,
                    is_limited, limited_per_user, is_sold_out,
                    title, metadata_json, status)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active')""",
                (
                    telegram_gift_id, owner_id, sender_id,
                    int(sender_name_hidden),
                    telegram_message_id, sticker_file_id, sticker_emoji,
                    stars_amount, convert_stars, upgrade_stars,
                    int(is_limited), int(limited_per_user), int(is_sold_out),
                    title, json.dumps(metadata),
                ),
            )
            gift_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            
            # Insert transaction log
            conn.execute(
                "INSERT INTO transactions (user_id, type, amount, reference_id, metadata_json) "
                "VALUES (?, 'gift_received', ?, ?, ?)",
                (owner_id, str(stars_amount or 0), gift_id, json.dumps(metadata)),
            )
            
            gift_row = conn.execute("SELECT * FROM gifts WHERE id = ?", (gift_id,)).fetchone()
            return dict(gift_row) if gift_row else None
    except Exception as e:
        logger.error("Transaction error in save_incoming_gift_transactional: %s", e)
        return None