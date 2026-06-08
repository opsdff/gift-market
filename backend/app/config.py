"""
Configuration loader for the Marketplace backend.
Loads from environment variables, falls back to .env file.
"""

import os
import json
from pathlib import Path
from typing import Optional

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# ── Paths ──────────────────────────────────────────────────────────
BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR

DB_PATH = DATA_DIR / "market.db"
ENV_PATH = DATA_DIR / ".env"

# ── Bot & Telegram ─────────────────────────────────────────────────
BOT_TOKEN: str = os.getenv("BOT_TOKEN", "")

# Telegram Bot API hash from my.telegram.org (for userbot)
API_ID: int = int(os.getenv("API_ID", "0"))
API_HASH: str = os.getenv("API_HASH", "")

# Session file for Pyrogram userbot (relay)
SESSION_PATH: str = os.getenv("SESSION_PATH", str(DATA_DIR / "sessions"))

# ── JWT ────────────────────────────────────────────────────────────
JWT_SECRET: str = os.getenv("JWT_SECRET", os.urandom(32).hex())
JWT_TTL_MINUTES: int = int(os.getenv("JWT_TTL_MINUTES", "15"))

# ── HD Wallet (TON) ────────────────────────────────────────────────
MASTER_SEED: Optional[str] = os.getenv("MASTER_SEED")
# If MASTER_SEED is not set, generate one on first run and save to .env
if not MASTER_SEED:
    import secrets
    MASTER_SEED = secrets.token_hex(32)
    try:
        with open(ENV_PATH, "a") as f:
            f.write(f"\nMASTER_SEED={MASTER_SEED}\n")
    except Exception:
        pass

MASTER_SEED = MASTER_SEED or ""

# ── Queue / Relay Limits ───────────────────────────────────────────
RELAY_ACTION_DELAY_MIN: float = float(os.getenv("RELAY_DELAY_MIN", "3.0"))
RELAY_ACTION_DELAY_MAX: float = float(os.getenv("RELAY_DELAY_MAX", "5.0"))
MAX_WITHDRAWALS_PER_HOUR: int = int(os.getenv("MAX_WITHDRAWALS_PER_HOUR", "3"))
MAX_CHANNELS_ON_RELAYER: int = int(os.getenv("MAX_CHANNELS_ON_RELAYER", "450"))

# ── Admin ──────────────────────────────────────────────────────────
ADMIN_IDS: list[int] = json.loads(os.getenv("ADMIN_IDS", "[]"))

# ── Validation ─────────────────────────────────────────────────────
def validate() -> list[str]:
    """Check required config and return list of missing keys."""
    errors = []
    if not BOT_TOKEN:
        errors.append("BOT_TOKEN is required")
    if not API_ID or API_ID == 0:
        errors.append("API_ID is required (from my.telegram.org)")
    if not API_HASH:
        errors.append("API_HASH is required (from my.telegram.org)")
    return errors