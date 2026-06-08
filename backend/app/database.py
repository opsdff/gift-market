"""
SQLite database setup with WAL mode and migration.
"""

import sqlite3
import time
import json
import logging
from pathlib import Path
from typing import Optional

from . import config

logger = logging.getLogger(__name__)

# ── Connection pool (single connection for main thread) ────────────
_conn: Optional[sqlite3.Connection] = None


def get_connection() -> sqlite3.Connection:
    """Get or create the singleton database connection."""
    global _conn
    if _conn is None:
        db_path: Path = config.DB_PATH
        logger.info("Opening database: %s", db_path)
        _conn = sqlite3.connect(
            str(db_path),
            timeout=5,
            check_same_thread=False,  # Used from async tasks; SQLite handles locking
        )
        _conn.row_factory = sqlite3.Row
        _conn.execute("PRAGMA journal_mode=WAL")
        _conn.execute("PRAGMA synchronous=NORMAL")
        _conn.execute("PRAGMA busy_timeout=5000")
        _conn.execute("PRAGMA foreign_keys=ON")
        _conn.execute("PRAGMA cache_size=-8000")  # 8 MB cache
    return _conn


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

    # Insert default settings
    defaults = [
        ("emergency_stop", "false"),
        ("gifts_paused", "false"),
        ("marketplace_paused", "false"),
        ("greetings_paused", "false"),
        ("schema_version", str(existing_version)),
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
    """Find user by telegram_id or create; return user dict."""
    conn = get_connection()
    row = conn.execute(
        "SELECT * FROM users WHERE telegram_id = ?", (telegram_id,)
    ).fetchone()

    if row:
        update_fields = []
        params = []
        for key in ("username", "first_name", "last_name", "language_code"):
            val = kwargs.get(key)
            if val is not None and str(val) != str(row[key]):
                update_fields.append(f"{key} = ?")
                params.append(val)
        if update_fields:
            params.append(telegram_id)
            conn.execute(
                f"UPDATE users SET {', '.join(update_fields)}, "
                f"updated_at = unixepoch() WHERE telegram_id = ?",
                params,
            )
            conn.commit()
        return dict(row)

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
    conn.commit()
    row = conn.execute(
        "SELECT * FROM users WHERE telegram_id = ?", (telegram_id,)
    ).fetchone()
    return dict(row)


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
    conn = get_connection()
    cur = conn.execute(
        "UPDATE gifts SET status = ? WHERE id = ?", (status, gift_id)
    )
    conn.commit()
    return cur.rowcount > 0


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


# ── Balance helpers ────────────────────────────────────────────────
def deduct_balance(user_id: int, amount_ton: str) -> bool:
    """Atomic balance deduction. Returns True if successful."""
    conn = get_connection()
    cur = conn.execute(
        "UPDATE users SET balance_ton = CAST(balance_ton AS REAL) - ? "
        "WHERE id = ? AND CAST(balance_ton AS REAL) >= ?",
        (amount_ton, user_id, amount_ton),
    )
    conn.commit()
    return cur.rowcount > 0


def add_balance(user_id: int, amount_ton: str):
    conn = get_connection()
    conn.execute(
        "UPDATE users SET balance_ton = CAST(balance_ton AS REAL) + ? WHERE id = ?",
        (amount_ton, user_id),
    )
    conn.commit()