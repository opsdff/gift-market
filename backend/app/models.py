"""
Pydantic models for request/response schemas.
"""

from datetime import datetime
from typing import Optional
from decimal import Decimal
from pydantic import BaseModel, Field, field_validator


# ── Auth ────────────────────────────────────────────────────────────

class AuthRequest(BaseModel):
    init_data: str = Field(..., description="Telegram WebApp initData string")


class AuthResponse(BaseModel):
    token: str
    user: dict


# ── Gifts ──────────────────────────────────────────────────────────

class GiftOut(BaseModel):
    id: int
    telegram_gift_id: str  # returned as string to preserve 64-bit precision in JS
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
    model_name: Optional[str] = None
    backdrop_name: Optional[str] = None
    pattern_name: Optional[str] = None

    class Config:
        from_attributes = True


class GiftListResponse(BaseModel):
    gifts: list[GiftOut]
    total: int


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


class AdminBanChargebackRequest(BaseModel):
    user_id: int
    reason: str = Field(..., min_length=3, max_length=500)


# ── Generic ────────────────────────────────────────────────────────

class StatusResponse(BaseModel):
    ok: bool
    message: str = ""


class HealthResponse(BaseModel):
    status: str = "ok"
    emergency_stop: bool = False
    uptime_seconds: Optional[int] = None


# ── Marketplace & Auctions ─────────────────────────────────────────

class CreateListingRequest(BaseModel):
    gift_id: int
    price_ton: str = Field(..., description="Цена продажи в TON (строка для точности)")

    @field_validator("price_ton")
    @classmethod
    def validate_price(cls, v: str) -> str:
        try:
            val = Decimal(v)
            if val <= 0:
                raise ValueError("Price must be greater than zero")
        except Exception as e:
            raise ValueError("Price must be a valid positive decimal number") from e
        return v


class CreateAuctionRequest(BaseModel):
    gift_id: int
    min_bid_ton: str = Field(..., description="Минимальная начальная ставка в TON")
    duration_seconds: int = Field(..., ge=1, description="Длительность аукциона в секундах")

    @field_validator("min_bid_ton")
    @classmethod
    def validate_min_bid(cls, v: str) -> str:
        try:
            val = Decimal(v)
            if val <= 0:
                raise ValueError("Minimum bid must be greater than zero")
        except Exception as e:
            raise ValueError("Minimum bid must be a valid positive decimal number") from e
        return v


class PlaceBidRequest(BaseModel):
    bid_amount_ton: str = Field(..., description="Размер ставки в TON")

    @field_validator("bid_amount_ton")
    @classmethod
    def validate_bid_amount(cls, v: str) -> str:
        try:
            val = Decimal(v)
            if val <= 0:
                raise ValueError("Bid amount must be greater than zero")
        except Exception as e:
            raise ValueError("Bid amount must be a valid positive decimal number") from e
        return v


class CreateEscrowRequest(BaseModel):
    channel_username: str = Field(..., description="Username канала (например, @my_channel)")
    price_ton: str = Field(..., description="Цена продажи в TON")

    @field_validator("price_ton")
    @classmethod
    def validate_price(cls, v: str) -> str:
        try:
            val = Decimal(v)
            if val <= 0:
                raise ValueError("Price must be greater than zero")
        except Exception as e:
            raise ValueError("Price must be a valid positive decimal number") from e
        return v


class ListOnchainGiftRequest(BaseModel):
    address: str
    name: str
    image: Optional[str] = None
    description: Optional[str] = None
    price_ton: str

    @field_validator("price_ton")
    @classmethod
    def validate_price(cls, v: str) -> str:
        try:
            val = Decimal(v)
            if val <= 0:
                raise ValueError("Price must be greater than zero")
        except Exception as e:
            raise ValueError("Price must be a valid positive decimal number") from e
        return v

# ── TonConnect (personal wallet linking for on-chain gift trading) ─
class TonProofDomain(BaseModel):
    lengthBytes: int
    value: str


class TonProof(BaseModel):
    timestamp: int
    domain: TonProofDomain
    signature: str
    payload: str


class ConnectWalletRequest(BaseModel):
    address: str
    network: Optional[str] = None
    public_key: str = Field(..., alias="publicKey")
    proof: TonProof

    model_config = {"populate_by_name": True}


class WalletConnectionOut(BaseModel):
    address: str
    network: Optional[str] = None
    connected_at: int


class ProofPayloadOut(BaseModel):
    payload: str


class ProjectWalletInfoOut(BaseModel):
    address: str
    memo: str
