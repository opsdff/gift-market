"""
Telegram initData validation (HMAC-SHA256) and JWT generation.
"""

import hashlib
import hmac
import json
import logging
import time
import urllib.parse
from typing import Optional

import jwt as pyjwt

from . import config

logger = logging.getLogger(__name__)

ALGORITHM = "HS256"


def _get_secret_key() -> bytes:
    """
    Derive the secret key for initData validation.
    HMAC-SHA256(b"WebAppData", bot_token)
    """
    return hmac.new(
        b"WebAppData", config.BOT_TOKEN.encode(), hashlib.sha256
    ).digest()


def validate_init_data(init_data: str) -> Optional[dict]:
    """
    Validate Telegram WebApp initData string.

    Returns parsed user_data dict on success, None on failure.
    """
    try:
        parsed = urllib.parse.parse_qs(init_data, keep_blank_values=True)
        data = {k: v[0] for k, v in parsed.items()}
    except Exception as exc:
        logger.warning("Failed to parse initData: %s", exc)
        return None

    # Extract hash and remove it from data check
    received_hash = data.pop("hash", None)
    if not received_hash:
        logger.warning("Missing hash in initData")
        return None

    # Check auth_date (reject older or future than 5 minutes)
    auth_date_str = data.get("auth_date")
    if auth_date_str:
        try:
            auth_ts = int(auth_date_str)
            now = int(time.time())
            if abs(now - auth_ts) > 300:  # 5 minutes
                logger.warning("initData expired or invalid time: diff=%ds", now - auth_ts)
                return None
        except (ValueError, TypeError):
            logger.warning("Invalid auth_date in initData")
            return None

    # Build data-check string: key=value sorted alphabetically, \n separated
    check_items = sorted(
        f"{k}={v}" for k, v in data.items() if k != "hash"
    )
    data_check_string = "\n".join(check_items)

    # Compute HMAC-SHA256
    secret_key = _get_secret_key()
    computed_hash = hmac.new(
        secret_key, data_check_string.encode(), hashlib.sha256
    ).hexdigest()

    if computed_hash != received_hash:
        logger.warning(
            "initData hash mismatch: computed=%s received=%s",
            computed_hash[:16], received_hash[:16],
        )
        return None

    # Parse user if present
    user_str = data.get("user")
    if user_str:
        try:
            user_data = json.loads(user_str)
        except json.JSONDecodeError:
            user_data = {}
    else:
        user_data = {}

    logger.info("initData validated for user_id=%s", user_data.get("id"))
    return user_data


def create_jwt(user_data: dict) -> Optional[str]:
    """Create a JWT token with user info, valid for JWT_TTL_MINUTES."""
    telegram_id = user_data.get("id")
    if not telegram_id:
        return None

    payload = {
        "telegram_id": telegram_id,
        "username": user_data.get("username", ""),
        "first_name": user_data.get("first_name", ""),
        "last_name": user_data.get("last_name", ""),
        "exp": int(time.time()) + config.JWT_TTL_MINUTES * 60,
        "iat": int(time.time()),
    }
    return pyjwt.encode(payload, config.JWT_SECRET, algorithm=ALGORITHM)


def decode_jwt(token: str) -> Optional[dict]:
    """Decode and verify a JWT token. Returns payload or None."""
    try:
        return pyjwt.decode(
            token, config.JWT_SECRET, algorithms=[ALGORITHM]
        )
    except pyjwt.ExpiredSignatureError:
        logger.warning("JWT token expired")
        return None
    except pyjwt.InvalidTokenError as exc:
        logger.warning("Invalid JWT token: %s", exc)
        return None