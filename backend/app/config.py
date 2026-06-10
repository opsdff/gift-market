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

# ── On-chain trading: only NFTs from these collections are supported ──
VERIFIED_COLLECTION_ADDRESSES: set = {
    "EQBG-g6ahkAUGWpefWbx-D_9sQ8oWbvy6puuq78U2c4NUDFS",
    "EQATuUGdvrjLvTWE5ppVFOVCqU2dlCLUnKTsu0n1JYm9la10",
    "EQBI07PXew94YQz7GwN72nPNGF6htSTOJkuU4Kx_bjTZv32U",
    "EQC6zjid8vJNEWqcXk10XjsdDLRKbcPZzbHusuEW6FokOWIm",
    "EQBlBJ4n01pmYez5VPd8Wo598s8agbQCyVOjucXKxLDAi9r7",
    "EQDc08YxzZWtlKAohSybNc3kXAkAPPtHch-jY_E6KMQ3b1mn",
}

# ── Project Wallet (receives funds for off-chain gift trading) ─────
# All TON for buying/selling off-chain (Telegram) gifts is sent to this single
# project wallet; deposits/withdrawals are matched to users via a per-user memo.
PROJECT_WALLET_ADDRESS: str = os.getenv("PROJECT_WALLET_ADDRESS", "")
# Mnemonic for the project wallet — required to send TON out when a user withdraws
# their off-chain balance back to their own wallet. Server-side secret only; never
# exposed via any API response. Kept in .env (git-ignored), not in the database.
PROJECT_WALLET_MNEMONIC: str = os.getenv("PROJECT_WALLET_MNEMONIC", "")

# ── TonConnect (personal wallet linking for on-chain gift trading) ─
TONCONNECT_MANIFEST_URL: str = os.getenv("TONCONNECT_MANIFEST_URL", "")
TONCONNECT_ALLOWED_DOMAINS: set = set(
    d.strip() for d in os.getenv("TONCONNECT_ALLOWED_DOMAINS", "").split(",") if d.strip()
)
TON_PROOF_MAX_AGE_SECONDS: int = int(os.getenv("TON_PROOF_MAX_AGE_SECONDS", "900"))

# ── Queue / Relay Limits ───────────────────────────────────────────
RELAY_ACTION_DELAY_MIN: float = float(os.getenv("RELAY_DELAY_MIN", "3.0"))
RELAY_ACTION_DELAY_MAX: float = float(os.getenv("RELAY_DELAY_MAX", "5.0"))
MAX_WITHDRAWALS_PER_HOUR: int = int(os.getenv("MAX_WITHDRAWALS_PER_HOUR", "3"))
MAX_CHANNELS_ON_RELAYER: int = int(os.getenv("MAX_CHANNELS_ON_RELAYER", "450"))

# ── Admin ──────────────────────────────────────────────────────────
ADMIN_IDS: list[int] = json.loads(os.getenv("ADMIN_IDS", "[]"))

# Channel where banned chargeback-fraud users are publicly listed
WALL_OF_SHAME_CHAT_ID: int = int(os.getenv("WALL_OF_SHAME_CHAT_ID", "-1003901974403"))

# Telegram's Stars fee for transferring a gift to the relay account, and how
# often (seconds) we poll the relay's Stars transaction history for refunds of it
GIFT_TRANSFER_COMMISSION_STARS: int = int(os.getenv("GIFT_TRANSFER_COMMISSION_STARS", "25"))
STARS_REFUND_POLL_INTERVAL: int = int(os.getenv("STARS_REFUND_POLL_INTERVAL", "300"))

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