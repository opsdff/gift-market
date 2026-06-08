"""
Pydantic models for request/response schemas.
"""

from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field


# ── Auth ────────────────────────────────────────────────────────────

class AuthRequest(BaseModel):
    init_data: str = Field(..., description="Telegram WebApp initData string")


class AuthResponse(BaseModel):
    token: str
    user: dict


# ── Gifts ──────────────────────────────────────────────────────────

class GiftOut(BaseModel):
    id: int
    telegram_gift_id: int
    owner_id: int
    sender_id: Optional[int] = None
    sender_name_hidden: bool = False
    sticker_file_id: Optional[str] = None
    sticker_emoji: Optional[str] = None
    stars_amount: Optional[int] = None
    convert_stars: Optional[int] = None
    upgrade_stars: Optional[int] = None
    is_limited: bool = False
    limited_per_user: bool = False
    is_sold_out: bool = False
    title: Optional[str] = None
    status: str = "active"
    created_at: int

    class Config:
        from_attributes = True


class GiftListResponse(BaseModel):
    gifts: list[GiftOut]
    total: int


class ConvertGiftRequest(BaseModel):
    gift_id: int


class SendGiftRequest(BaseModel):
    gift_id: int
    to_username: str = Field(..., description="Telegram @username of recipient")


# ── Transactions ───────────────────────────────────────────────────

class TransactionOut(BaseModel):
    id: int
    user_id: int
    type: str
    reference_id: Optional[int] = None
    amount: str = "0"
    metadata_json: Optional[str] = None
    created_at: int


class TransactionListResponse(BaseModel):
    transactions: list[TransactionOut]
    total: int


# ── Admin ──────────────────────────────────────────────────────────

class AdminSetDiscountRequest(BaseModel):
    user_id: int
    discount_until: int  # unix timestamp
    discount_rate: float = Field(..., ge=0.0, le=1.0)


class AdminEmergencyStopRequest(BaseModel):
    stop: bool  # True = activate kill switch


# ── Generic ────────────────────────────────────────────────────────

class StatusResponse(BaseModel):
    ok: bool
    message: str = ""


class HealthResponse(BaseModel):
    status: str = "ok"
    emergency_stop: bool = False
    uptime_seconds: Optional[int] = None