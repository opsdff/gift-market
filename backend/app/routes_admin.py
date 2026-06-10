"""
Admin endpoints: kill switch, audit, discount management.
"""

import logging
import asyncio

from fastapi import APIRouter, Depends, HTTPException

from . import database as db
from . import relay
from .routes_api import get_current_admin
from . import config
from .models import (
    AdminSetDiscountRequest,
    AdminEmergencyStopRequest,
    AdminBanChargebackRequest,
    HealthResponse,
    StatusResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/admin", tags=["Admin"])


@router.get("/health", response_model=HealthResponse)
async def health_check():
    """Public health check (no auth needed)."""
    emergency_stop = await asyncio.to_thread(db.is_emergency_stop)
    return HealthResponse(
        status="ok",
        emergency_stop=emergency_stop,
    )


@router.post("/emergency-stop", response_model=StatusResponse)
async def emergency_stop(
    request: AdminEmergencyStopRequest,
    admin: dict = Depends(get_current_admin),
):
    """
    Emergency Kill Switch:
    - Sets system flag
    - Clears relay queue
    - Blocks marketplace, deposits, withdrawals, greetings
    """
    if request.stop:
        await asyncio.to_thread(db.set_setting, "emergency_stop", "true")
        relay.clear_queue()
        logger.warning("EMERGENCY STOP activated by admin %d", admin["id"])
    else:
        await asyncio.to_thread(db.set_setting, "emergency_stop", "false")
        logger.info("Emergency STOP deactivated by admin %d", admin["id"])

    await asyncio.to_thread(
        db.add_audit_log,
        admin_id=admin["id"],
        action="emergency_stop",
        details={"stop": request.stop},
    )

    msg = "Emergency stop ACTIVATED" if request.stop else "Emergency stop DEACTIVATED"
    return StatusResponse(ok=True, message=msg)


@router.post("/set-discount", response_model=StatusResponse)
async def set_discount(
    request: AdminSetDiscountRequest,
    admin: dict = Depends(get_current_admin),
):
    """Set bug bounty discount for a user."""
    target = await asyncio.to_thread(db.get_user_by_id, request.user_id)
    if not target:
        raise HTTPException(status_code=404, detail="User not found")

    def do_update():
        conn = db.get_connection()
        conn.execute(
            "UPDATE users SET commission_discount_until = ?, discount_rate = ? WHERE id = ?",
            (request.discount_until, request.discount_rate, request.user_id),
        )
        conn.commit()
    await asyncio.to_thread(do_update)

    await asyncio.to_thread(
        db.add_audit_log,
        admin_id=admin["id"],
        action="set_discount",
        details={
            "target_user_id": request.user_id,
            "discount_until": request.discount_until,
            "discount_rate": request.discount_rate,
        },
    )

    logger.info(
        "Admin %d set discount for user %d: rate=%.2f until=%d",
        admin["id"], request.user_id,
        request.discount_rate, request.discount_until,
    )

    return StatusResponse(
        ok=True,
        message=f"Discount set: rate={request.discount_rate} until={request.discount_until}",
    )


@router.post("/ban-chargeback", response_model=StatusResponse)
async def ban_chargeback_user(
    request: AdminBanChargebackRequest,
    admin: dict = Depends(get_current_admin),
):
    """
    Ban a user who reversed (charged back) the Telegram Stars transfer-commission
    payment after the relay already moved their gift onto the marketplace —
    effectively reclaiming the gift for free. Bans the account and publishes
    the case to the public Wall of Shame channel.
    """
    target = await asyncio.to_thread(db.get_user_by_id, request.user_id)
    if not target:
        raise HTTPException(status_code=404, detail="User not found")

    banned = await asyncio.to_thread(db.ban_user, request.user_id, admin["id"], request.reason)
    if not banned:
        raise HTTPException(status_code=500, detail="Failed to ban user")

    logger.warning(
        "Admin %d banned user %d for chargeback fraud: %s",
        admin["id"], request.user_id, request.reason,
    )

    handle = f"@{target['username']}" if target.get("username") else f"id{target['telegram_id']}"
    shame_text = (
        "🚫 ДОСКА ПОЗОРА\n\n"
        f"Пользователь: {handle} (tg_id: {target['telegram_id']})\n"
        f"Причина бана: {request.reason}\n\n"
        "Чарджбек комиссии за передачу подарка релееру с возвратом подарка "
        "себе на маркете — мошенничество. Аккаунт заблокирован навсегда."
    )
    relay.enqueue(
        "send_message",
        {"chat_id": config.WALL_OF_SHAME_CHAT_ID, "text": shame_text},
        admin["id"],
    )

    return StatusResponse(ok=True, message=f"User {request.user_id} banned and published to Wall of Shame")


@router.get("/audit-log")
async def get_audit_log(
    limit: int = 100,
    admin: dict = Depends(get_current_admin),
):
    """Fetch recent audit log entries."""
    def fetch_audit():
        return db.get_connection().execute(
            "SELECT * FROM audit_log ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    rows = await asyncio.to_thread(fetch_audit)
    return {"entries": [dict(r) for r in rows], "total": len(rows)}


@router.get("/users")
async def list_users(
    limit: int = 100,
    offset: int = 0,
    admin: dict = Depends(get_current_admin),
):
    """List all registered users."""
    def fetch_users():
        return db.get_connection().execute(
            "SELECT id, telegram_id, username, first_name, balance_ton, "
            "is_admin, created_at FROM users ORDER BY id ASC LIMIT ? OFFSET ?",
            (limit, offset),
        ).fetchall()
    rows = await asyncio.to_thread(fetch_users)
    return {"users": [dict(r) for r in rows], "total": len(rows)}


@router.get("/stats")
async def get_stats(admin: dict = Depends(get_current_admin)):
    """Get system statistics."""
    def fetch_stats():
        conn = db.get_connection()
        total_users = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        total_gifts = conn.execute(
            "SELECT COUNT(*) FROM gifts WHERE status = 'active'"
        ).fetchone()[0]
        total_tx = conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
        total_escrow = conn.execute("SELECT COUNT(*) FROM escrow_trades").fetchone()[0]
        emergency = db.is_emergency_stop()
        return total_users, total_gifts, total_tx, total_escrow, emergency

    total_users, total_gifts, total_tx, total_escrow, emergency = await asyncio.to_thread(fetch_stats)

    return {
        "total_users": total_users,
        "active_gifts": total_gifts,
        "transactions": total_tx,
        "escrow_trades": total_escrow,
        "emergency_stop": emergency,
    }