"""
Admin endpoints: kill switch, audit, discount management.
"""

import logging

from fastapi import APIRouter, Depends, HTTPException

from . import database as db
from . import relay
from .routes_api import get_current_admin
from .models import (
    AdminSetDiscountRequest,
    AdminEmergencyStopRequest,
    HealthResponse,
    StatusResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/admin", tags=["Admin"])


@router.get("/health", response_model=HealthResponse)
async def health_check():
    """Public health check (no auth needed)."""
    return HealthResponse(
        status="ok",
        emergency_stop=db.is_emergency_stop(),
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
        db.set_setting("emergency_stop", "true")
        relay.clear_queue()
        logger.warning("EMERGENCY STOP activated by admin %d", admin["id"])
    else:
        db.set_setting("emergency_stop", "false")
        logger.info("Emergency STOP deactivated by admin %d", admin["id"])

    db.add_audit_log(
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
    target = db.get_user_by_id(request.user_id)
    if not target:
        raise HTTPException(status_code=404, detail="User not found")

    conn = db.get_connection()
    conn.execute(
        "UPDATE users SET commission_discount_until = ?, discount_rate = ? WHERE id = ?",
        (request.discount_until, request.discount_rate, request.user_id),
    )
    conn.commit()

    db.add_audit_log(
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


@router.get("/audit-log")
async def get_audit_log(
    limit: int = 100,
    admin: dict = Depends(get_current_admin),
):
    """Fetch recent audit log entries."""
    rows = db.get_connection().execute(
        "SELECT * FROM audit_log ORDER BY created_at DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return {"entries": [dict(r) for r in rows], "total": len(rows)}


@router.get("/users")
async def list_users(
    limit: int = 100,
    offset: int = 0,
    admin: dict = Depends(get_current_admin),
):
    """List all registered users."""
    rows = db.get_connection().execute(
        "SELECT id, telegram_id, username, first_name, balance_ton, "
        "is_admin, created_at FROM users ORDER BY id ASC LIMIT ? OFFSET ?",
        (limit, offset),
    ).fetchall()
    return {"users": [dict(r) for r in rows], "total": len(rows)}


@router.get("/stats")
async def get_stats(admin: dict = Depends(get_current_admin)):
    """Get system statistics."""
    conn = db.get_connection()
    total_users = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    total_gifts = conn.execute(
        "SELECT COUNT(*) FROM gifts WHERE status = 'active'"
    ).fetchone()[0]
    total_tx = conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
    total_escrow = conn.execute("SELECT COUNT(*) FROM escrow_trades").fetchone()[0]

    return {
        "total_users": total_users,
        "active_gifts": total_gifts,
        "transactions": total_tx,
        "escrow_trades": total_escrow,
        "emergency_stop": db.is_emergency_stop(),
    }