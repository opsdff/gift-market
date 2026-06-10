"""
Marketplace Backend — Entry Point.
Starts FastAPI, Pyrogram relay client, and queue worker in a single process.
"""

import asyncio
import logging
import time
import sys

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import config
from app.database import migrate, get_connection
from app.relay import start_client, register_handlers, start_worker, start_refund_watcher
from app.routes_api import router as api_router
from app.routes_admin import router as admin_router

# ── Logging ────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("main")

# ── App start timestamp ───────────────────────────────────────────
START_TIME = int(time.time())

# ── FastAPI App ────────────────────────────────────────────────────
app = FastAPI(title="Holie Market 🕳️", version="0.1.0")

_CORS_ORIGINS = [
    "https://frontend-liard-nine-43.vercel.app",
    "http://localhost:3000",
    "http://127.0.0.1:3000",
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)
app.include_router(admin_router)


# ── Root endpoint ──────────────────────────────────────────────────
@app.get("/")
async def root():
    return {
        "name": "Holie Market 🕳️",
        "version": "0.1.0",
        "uptime": int(time.time()) - START_TIME,
    }


# ── Lifespan / Shutdown ───────────────────────────────────────────
relay_client = None


@app.on_event("startup")
async def startup():
    global relay_client

    # Validate config
    errors = config.validate()
    if errors:
        logger.error(
            "Configuration errors:\n  %s",
            "\n  ".join(errors),
        )
        sys.exit(1)

    # Run database migrations
    logger.info("Running DB migrations …")
    migrate()
    logger.info("DB ready")

    # Start relay queue worker
    await start_worker()

    # Start Pyrogram relay client (blocking — runs in executor)
    loop = asyncio.get_event_loop()
    relay_client = await loop.run_in_executor(None, lambda: start_client())

    # Register raw update handlers for gift detection
    register_handlers(relay_client)

    # Watch for chargebacks of the gift-transfer Stars commission (auto-ban)
    await start_refund_watcher()

    logger.info("✅ Marketplace backend started")


@app.on_event("shutdown")
async def shutdown():
    from app.relay import stop_client, stop_worker, stop_refund_watcher
    await stop_refund_watcher()
    await stop_worker()
    await asyncio.to_thread(stop_client)
    logger.info("👋 Marketplace backend stopped")


# ── CLI entry ──────────────────────────────────────────────────────
if __name__ == "__main__":
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8006,
        reload=False,
        log_level="info",
    )