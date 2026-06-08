"""
FastAPI routes for the Mini App public API.
"""

import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Header
from pydantic import BaseModel

from . import config
from . import database as db
from . import auth
from . import relay
from .models import (
    AuthRequest,
    AuthResponse,
    GiftListResponse,
    GiftOut,
    ConvertGiftRequest,
    SendGiftRequest,
    TransactionListResponse,
    TransactionOut,
    StatusResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["API"])


# ── Dependency: extract authenticated user from JWT ────────────────
async def get_current_user(
    authorization: Optional[str] = Header(None),
) -> dict:
    if not authorization:
        raise HTTPException(status_code=401, detail="Missing Authorization header")
    token = authorization.replace("Bearer ", "")
    payload = auth.decode_jwt(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    user = db.get_user_by_telegram_id(payload["telegram_id"])
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    return user


async def get_current_admin(user: dict = Depends(get_current_user)) -> dict:
    if not user.get("is_admin"):
        raise HTTPException(status_code=403, detail="Admin access required")
    return user


# ── Helpers ─────────────────────────────────────────────────────────
def _gift_to_out(g: dict) -> GiftOut:
    return GiftOut(
        id=g["id"],
        telegram_gift_id=g["telegram_gift_id"],
        owner_id=g["owner_id"],
        sender_id=g["sender_id"],
        sender_name_hidden=bool(g["sender_name_hidden"]),
        sticker_file_id=g.get("sticker_file_id"),
        sticker_emoji=g.get("sticker_emoji"),
        stars_amount=g.get("stars_amount"),
        convert_stars=g.get("convert_stars"),
        upgrade_stars=g.get("upgrade_stars"),
        is_limited=bool(g["is_limited"]),
        limited_per_user=bool(g.get("limited_per_user", 0)),
        is_sold_out=bool(g.get("is_sold_out", 0)),
        title=g.get("title"),
        status=g["status"],
        created_at=g["created_at"],
    )


# ── Auth endpoints ──────────────────────────────────────────────────

@router.post("/auth/login", response_model=AuthResponse)
async def login(request: AuthRequest):
    """
    Validate Telegram WebApp initData and return JWT + user info.
    """
    user_data = auth.validate_init_data(request.init_data)
    if not user_data:
        raise HTTPException(status_code=401, detail="Invalid or expired initData")

    token = auth.create_jwt(user_data)
    if not token:
        raise HTTPException(status_code=401, detail="Could not create token")

    # Create or update user in DB
    app_user = db.get_or_create_user(
        telegram_id=user_data.get("id"),
        username=user_data.get("username"),
        first_name=user_data.get("first_name"),
        last_name=user_data.get("last_name"),
        language_code=user_data.get("language_code", "en"),
    )

    # Check if user is admin
    app_user["is_admin"] = int(user_data.get("id") in config.ADMIN_IDS)
    if app_user["is_admin"]:
        db.get_connection().execute(
            "UPDATE users SET is_admin = 1 WHERE id = ?", (app_user["id"],)
        )
        db.get_connection().commit()

    return AuthResponse(token=token, user=app_user)


# ── Gift endpoints ──────────────────────────────────────────────────

@router.get("/gifts", response_model=GiftListResponse)
async def list_gifts(
    status: str = "active",
    user: dict = Depends(get_current_user),
):
    """List gifts owned by the authenticated user."""
    gifts = db.get_user_gifts(user["id"], status)
    return GiftListResponse(
        gifts=[_gift_to_out(g) for g in gifts],
        total=len(gifts),
    )


@router.get("/gifts/{gift_id}", response_model=GiftOut)
async def get_gift_detail(
    gift_id: int,
    user: dict = Depends(get_current_user),
):
    """Get a single gift by ID (owner check)."""
    gift = db.get_gift(gift_id)
    if not gift:
        raise HTTPException(status_code=404, detail="Gift not found")
    if gift["owner_id"] != user["id"]:
        raise HTTPException(status_code=403, detail="Not your gift")
    return _gift_to_out(gift)


@router.post("/gifts/{gift_id}/convert", response_model=StatusResponse)
async def convert_gift(
    gift_id: int,
    user: dict = Depends(get_current_user),
):
    """
    Convert (destroy) a gift to add its convert_stars value to user balance.
    NOTE: This marks it as 'converted' — actual Telegram conversion
    (payments.convertStarGift) is not possible from userbot directly.
    For now, this is an app-level conversion tracking.
    """
    gift = db.get_gift(gift_id)
    if not gift:
        raise HTTPException(status_code=404, detail="Gift not found")
    if gift["owner_id"] != user["id"]:
        raise HTTPException(status_code=403, detail="Not your gift")
    if gift["status"] != "active":
        raise HTTPException(status_code=400, detail="Gift is not active")

    convert_val = gift.get("convert_stars") or 0

    db.update_gift_status(gift_id, "converted")
    db.add_transaction(
        user_id=user["id"],
        tx_type="gift_converted",
        amount=str(convert_val),
        reference_id=gift_id,
        metadata={
            "convert_stars": convert_val,
            "telegram_gift_id": gift["telegram_gift_id"],
        },
    )

    logger.info(
        "Gift %d converted for user %d: +%s stars",
        gift_id, user["id"], convert_val,
    )

    return StatusResponse(
        ok=True,
        message=f"Gift converted. +{convert_val} stars added to balance.",
    )


@router.post("/gifts/{gift_id}/send", response_model=StatusResponse)
async def send_gift(
    gift_id: int,
    request: SendGiftRequest,
    user: dict = Depends(get_current_user),
):
    """
    Send an app-stored gift to a Telegram user via the relay queue.
    """
    if db.is_emergency_stop():
        raise HTTPException(status_code=503, detail="System under maintenance")

    success = await relay.send_gift_via_relay(
        gift_db_id=gift_id,
        owner_user_id=user["id"],
        to_username=request.to_username,
    )
    if not success:
        raise HTTPException(status_code=400, detail="Failed to queue gift send")

    return StatusResponse(
        ok=True,
        message=f"Gift send queued to @{request.to_username}",
    )


# ── Transaction endpoints ───────────────────────────────────────────

@router.get("/transactions", response_model=TransactionListResponse)
async def list_transactions(
    limit: int = 50,
    user: dict = Depends(get_current_user),
):
    txs = db.get_user_transactions(user["id"], limit)
    return TransactionListResponse(
        transactions=[TransactionOut(**t) for t in txs],
        total=len(txs),
    )


# ── User endpoints ──────────────────────────────────────────────────

@router.get("/me")
async def get_me(user: dict = Depends(get_current_user)):
    """Get current user profile with balance."""
    return {
        "id": user["id"],
        "telegram_id": user["telegram_id"],
        "username": user["username"],
        "first_name": user["first_name"],
        "balance_ton": user["balance_ton"],
        "is_admin": bool(user["is_admin"]),
        "discount_rate": user["discount_rate"],
        "commission_discount_until": user.get("commission_discount_until"),
    }