"""
FastAPI routes for the Mini App public API.
"""

import logging
import asyncio
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Header
from pydantic import BaseModel

from . import config
from . import database as db
from . import auth
from . import relay
from . import escrow
from . import wallet
from . import tonproof
from .models import (
    AuthRequest,
    AuthResponse,
    GiftListResponse,
    GiftOut,
    SendGiftRequest,
    TransactionListResponse,
    TransactionOut,
    StatusResponse,
    CreateListingRequest,
    CreateAuctionRequest,
    PlaceBidRequest,
    CreateEscrowRequest,
    ListOnchainGiftRequest,
    ConnectWalletRequest,
    WalletConnectionOut,
    ProofPayloadOut,
    ProjectWalletInfoOut,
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
    user = await asyncio.to_thread(db.get_user_by_telegram_id, payload["telegram_id"])
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    if user.get("is_banned"):
        raise HTTPException(status_code=403, detail="Account banned: " + (user.get("ban_reason") or "policy violation"))
    return user


async def get_current_admin(user: dict = Depends(get_current_user)) -> dict:
    if not user.get("is_admin"):
        raise HTTPException(status_code=403, detail="Admin access required")
    return user


# ── Helpers ─────────────────────────────────────────────────────────
def _gift_to_out(g: dict) -> GiftOut:
    import json as _json
    meta: dict = {}
    try:
        meta = _json.loads(g.get("metadata_json") or "{}")
    except Exception:
        pass
    return GiftOut(
        id=g["id"],
        telegram_gift_id=str(g["telegram_gift_id"]),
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
        model_name=meta.get("model_name"),
        backdrop_name=meta.get("backdrop_name"),
        pattern_name=meta.get("pattern_name"),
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
    app_user = await asyncio.to_thread(
        db.get_or_create_user,
        telegram_id=user_data.get("id"),
        username=user_data.get("username"),
        first_name=user_data.get("first_name"),
        last_name=user_data.get("last_name"),
        language_code=user_data.get("language_code", "en"),
    )

    # Check if user is admin (always sync with config to prevent privilege persistence)
    is_admin = int(user_data.get("id") in config.ADMIN_IDS)
    app_user["is_admin"] = is_admin
    def sync_admin():
        conn = db.get_connection()
        conn.execute(
            "UPDATE users SET is_admin = ? WHERE id = ?", (is_admin, app_user["id"])
        )
        conn.commit()
    await asyncio.to_thread(sync_admin)

    return AuthResponse(token=token, user=app_user)


# ── Gift endpoints ──────────────────────────────────────────────────

@router.get("/gifts", response_model=GiftListResponse)
async def list_gifts(
    status: str = "active",
    user: dict = Depends(get_current_user),
):
    """List gifts owned by the authenticated user."""
    gifts = await asyncio.to_thread(db.get_user_gifts, user["id"], status)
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
    gift = await asyncio.to_thread(db.get_gift, gift_id)
    if not gift:
        raise HTTPException(status_code=404, detail="Gift not found")
    if gift["owner_id"] != user["id"]:
        raise HTTPException(status_code=403, detail="Not your gift")
    return _gift_to_out(gift)


@router.post("/gifts/{gift_id}/send", response_model=StatusResponse)
async def send_gift(
    gift_id: int,
    request: SendGiftRequest,
    user: dict = Depends(get_current_user),
):
    """
    Send an app-stored gift to a Telegram user via the relay queue.
    """
    if await asyncio.to_thread(db.is_emergency_stop):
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
    txs = await asyncio.to_thread(db.get_user_transactions, user["id"], limit)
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
        "onchain_wallet_address": user.get("onchain_wallet_address"),
        "onchain_balance_ton": user.get("onchain_balance_ton", "10.0"),
    }


# ── Marketplace Endpoints ───────────────────────────────────────────

@router.get("/marketplace")
async def list_marketplace():
    listings = await asyncio.to_thread(db.get_marketplace_listings)
    return {"listings": listings, "total": len(listings)}


@router.post("/marketplace/list", response_model=StatusResponse)
async def list_gift_for_sale(
    request: CreateListingRequest,
    user: dict = Depends(get_current_user),
):
    listing = await asyncio.to_thread(
        db.create_marketplace_listing,
        gift_id=request.gift_id,
        seller_id=user["id"],
        price_ton=request.price_ton
    )
    if not listing:
        raise HTTPException(status_code=400, detail="Failed to list gift. Make sure you own it and it is active.")
    return StatusResponse(ok=True, message=f"Gift successfully listed for sale at {request.price_ton} TON.")


@router.post("/marketplace/{listing_id}/buy", response_model=StatusResponse)
async def buy_gift_listing(
    listing_id: int,
    user: dict = Depends(get_current_user),
):
    success = await asyncio.to_thread(
        db.buy_marketplace_listing,
        listing_id=listing_id,
        buyer_id=user["id"]
    )
    if not success:
        raise HTTPException(status_code=400, detail="Failed to buy listing. Check your balance or listing status.")
    return StatusResponse(ok=True, message="Gift purchased successfully!")


# ── Auction Endpoints ───────────────────────────────────────────────

@router.get("/auctions")
async def list_auctions():
    auctions = await asyncio.to_thread(db.get_active_auctions)
    return {"auctions": auctions, "total": len(auctions)}


@router.post("/auctions/create", response_model=StatusResponse)
async def create_new_auction(
    request: CreateAuctionRequest,
    user: dict = Depends(get_current_user),
):
    auction = await asyncio.to_thread(
        db.create_auction,
        gift_id=request.gift_id,
        seller_id=user["id"],
        min_bid_ton=request.min_bid_ton,
        duration_seconds=request.duration_seconds
    )
    if not auction:
        raise HTTPException(status_code=400, detail="Failed to create auction. Verify ownership and gift state.")
    return StatusResponse(ok=True, message="Auction created successfully!")


@router.post("/auctions/{auction_id}/bid", response_model=StatusResponse)
async def place_bid(
    auction_id: int,
    request: PlaceBidRequest,
    user: dict = Depends(get_current_user),
):
    success = await asyncio.to_thread(
        db.place_auction_bid,
        auction_id=auction_id,
        bidder_id=user["id"],
        bid_amount_ton=request.bid_amount_ton
    )
    if not success:
        raise HTTPException(
            status_code=400, 
            detail="Failed to place bid. Ensure your bid is higher than current highest + 0.1 TON and you have enough balance."
        )
    return StatusResponse(ok=True, message="Bid placed successfully!")


@router.post("/auctions/{auction_id}/complete", response_model=StatusResponse)
async def end_auction(
    auction_id: int,
    user: dict = Depends(get_current_user),
):
    # Fetch auction details to check BOLA authorization
    def get_auc():
        return db.get_connection().execute("SELECT seller_id, highest_bidder_id FROM auctions WHERE id = ?", (auction_id,)).fetchone()
    
    auc = await asyncio.to_thread(get_auc)
    if not auc:
        raise HTTPException(status_code=404, detail="Auction not found")
        
    # BOLA check: Only seller, winner (highest bidder), or admin can complete the auction
    if user["id"] != auc["seller_id"] and user["id"] != auc["highest_bidder_id"] and not user.get("is_admin"):
        raise HTTPException(status_code=403, detail="Not authorized to complete this auction")

    success = await asyncio.to_thread(db.complete_auction, auction_id=auction_id)
    if not success:
        raise HTTPException(status_code=400, detail="Failed to complete auction. Ensure it is active and expired.")
    return StatusResponse(ok=True, message="Auction closed/completed successfully.")


# ── Escrow Endpoints (Disabled for now) ─────────────────────────────
"""
@router.get("/escrows")
async def list_escrows(
    user: dict = Depends(get_current_user),
):
    # List pending escrows as well as user's own escrows.
    pending = await asyncio.to_thread(escrow.get_pending_escrows)
    user_trades = await asyncio.to_thread(escrow.get_user_escrows, user["id"])
    return {
        "pending": pending,
        "user_trades": user_trades,
    }


@router.post("/escrows/create", response_model=StatusResponse)
async def create_escrow_listing(
    request: CreateEscrowRequest,
    user: dict = Depends(get_current_user),
):
    # Create a channel escrow listing.
    if await asyncio.to_thread(db.is_emergency_stop):
        raise HTTPException(status_code=503, detail="System under maintenance")

    channel_username = request.channel_username.strip()
    if not channel_username.startswith("@"):
        channel_username = "@" + channel_username

    has_privileges, channel_id, err_msg = await relay.check_channel_privileges(
        channel_username, user["telegram_id"]
    )
    if not has_privileges:
        raise HTTPException(
            status_code=400,
            detail=f"Verification failed: {err_msg or 'make sure userbot is added as admin with promote rights'}"
        )

    res = await asyncio.to_thread(
        escrow.create_escrow,
        seller_id=user["id"],
        channel_id=channel_id,
        channel_username=channel_username,
        price_ton=request.price_ton,
    )
    if not res:
        raise HTTPException(
            status_code=400,
            detail="Failed to create escrow listing. A pending escrow might already exist for this channel."
        )

    return StatusResponse(
        ok=True,
        message=f"Escrow listing created for {channel_username}!"
    )


@router.post("/escrows/{escrow_id}/buy", response_model=StatusResponse)
async def buy_escrow_listing(
    escrow_id: int,
    user: dict = Depends(get_current_user),
):
    # Buy an escrow channel listing.
    if await asyncio.to_thread(db.is_emergency_stop):
        raise HTTPException(status_code=503, detail="System under maintenance")

    def get_esc():
        conn = db.get_connection()
        return conn.execute("SELECT * FROM escrow_trades WHERE id = ?", (escrow_id,)).fetchone()
    
    esc_row = await asyncio.to_thread(get_esc)
    if not esc_row:
        raise HTTPException(status_code=404, detail="Escrow trade not found")
    
    esc = dict(esc_row)
    if esc["status"] != "pending":
        raise HTTPException(status_code=400, detail="Escrow listing is not pending")
    if esc["seller_id"] == user["id"]:
        raise HTTPException(status_code=400, detail="You cannot buy your own escrow listing")

    success = await asyncio.to_thread(escrow.buy_escrow, escrow_id, user["id"])
    if not success:
        raise HTTPException(
            status_code=400,
            detail="Purchase failed. Check your balance or if the listing is still available."
        )

    buyer_username = user.get("username") or str(user["telegram_id"])
    
    relay.enqueue(
        action_type="transfer_channel",
        params={
            "chat_id": esc["channel_id"],
            "buyer_username": buyer_username,
            "escrow_id": escrow_id,
            "buyer_user_id": user["id"],
        },
        user_id=user["id"]
    )

    return StatusResponse(
        ok=True,
        message="Purchase processed! The channel is being transferred to you."
    )


@router.post("/escrows/{escrow_id}/cancel", response_model=StatusResponse)
async def cancel_escrow_listing(
    escrow_id: int,
    user: dict = Depends(get_current_user),
):
    # Cancel an escrow trade.
    if await asyncio.to_thread(db.is_emergency_stop):
        raise HTTPException(status_code=503, detail="System under maintenance")

    success, err_msg, esc = await asyncio.to_thread(
        escrow.cancel_escrow,
        escrow_id=escrow_id,
        user_id=user["id"],
        is_admin=bool(user.get("is_admin")),
    )
    if not success:
        raise HTTPException(status_code=400, detail=err_msg or "Failed to cancel escrow")

    relay.enqueue(
        action_type="leave_channel",
        params={
            "chat_id": esc["channel_id"],
        },
        user_id=user["id"]
    )

    return StatusResponse(
        ok=True,
        message=f"Escrow trade cancelled successfully. { 'Buyer refunded.' if esc['status'] == 'refunded' else '' }"
    )
"""


# ── Wallets ─────────────────────────────────────────────────────────
# Two distinct wallets are used:
#  1. The PROJECT wallet — a single address that receives/sends all TON for
#     buying & selling off-chain (Telegram) gifts. Deposits/withdrawals are
#     matched to a user via a per-user memo (comment).
#  2. The user's OWN wallet — linked via TonConnect with a ton_proof
#     signature, used to trade on-chain NFTs directly from their wallet.

@router.get("/wallet/project-info", response_model=ProjectWalletInfoOut)
async def get_project_wallet_info(user: dict = Depends(get_current_user)):
    """Project wallet address + the memo this user must include on deposits/withdrawals
    so off-chain gift purchases/sales can be matched to their account."""
    info = tonproof.project_wallet_info(user["id"])
    return ProjectWalletInfoOut(**info)


@router.get("/wallet/proof-payload", response_model=ProofPayloadOut)
async def get_ton_proof_payload(user: dict = Depends(get_current_user)):
    """Issue a short-lived challenge payload for TonConnect ton_proof signing."""
    return ProofPayloadOut(payload=tonproof.generate_payload(user["id"]))


@router.post("/wallet/connect", response_model=WalletConnectionOut)
async def connect_wallet(
    request: ConnectWalletRequest,
    user: dict = Depends(get_current_user),
):
    """Link the user's own TON wallet via TonConnect, verifying its ton_proof
    signature so on-chain NFTs can be traded directly from that wallet."""
    if not tonproof.validate_payload(user["id"], request.proof.payload):
        raise HTTPException(status_code=400, detail="Proof payload is invalid or expired. Request a new one.")

    proof_dict = {
        "timestamp": request.proof.timestamp,
        "domain": {"lengthBytes": request.proof.domain.lengthBytes, "value": request.proof.domain.value},
        "signature": request.proof.signature,
        "payload": request.proof.payload,
    }
    if not tonproof.verify_proof(request.address, request.public_key, proof_dict):
        raise HTTPException(status_code=400, detail="Wallet signature verification failed.")

    conn_row = await asyncio.to_thread(
        db.set_wallet_connection, user["id"], request.address, request.public_key, request.network
    )
    return WalletConnectionOut(
        address=conn_row["ton_address"],
        network=conn_row["network"],
        connected_at=conn_row["connected_at"],
    )


@router.get("/wallet/connection")
async def get_wallet_connection(user: dict = Depends(get_current_user)):
    """Return the user's currently linked TonConnect wallet, if any."""
    row = await asyncio.to_thread(db.get_wallet_connection, user["id"])
    if not row:
        return {"connection": None}
    return {"connection": WalletConnectionOut(
        address=row["ton_address"], network=row["network"], connected_at=row["connected_at"]
    )}


@router.delete("/wallet/connection", response_model=StatusResponse)
async def disconnect_wallet(user: dict = Depends(get_current_user)):
    """Unlink the user's TonConnect wallet."""
    await asyncio.to_thread(db.remove_wallet_connection, user["id"])
    return StatusResponse(ok=True, message="Wallet disconnected")


# ── On-chain Gift Trading Endpoints ─────────────────────────────────

@router.get("/onchain/collections")
async def list_onchain_collections(user: dict = Depends(get_current_user)):
    """
    Verified collections supported for on-chain trading, with parsed metadata
    (name, description, image) and a count of items currently listed for sale —
    used to render collection cards and power the by-collection filter.
    """
    verified = await wallet.get_verified_collections()

    metas = await asyncio.gather(*(wallet.fetch_collection_metadata(addr) for addr in verified.keys()))

    def count_active_listings():
        conn = db.get_connection()
        counts = {}
        for addr in verified.keys():
            row = conn.execute(
                "SELECT COUNT(*) AS c FROM marketplace_listings ml "
                "JOIN gifts g ON ml.gift_id = g.id "
                "WHERE ml.status = 'active' AND g.metadata_json LIKE ?",
                (f'%"collection_address": "{addr}"%',)
            ).fetchone()
            counts[addr] = row["c"] if row else 0
        return counts

    listing_counts = await asyncio.to_thread(count_active_listings)

    collections = []
    for meta in metas:
        addr = meta["collection_address"]
        collections.append({
            "collection_address": addr,
            "name": meta["name"],
            "description": meta["description"],
            "image": meta["image"],
            "items_count": meta["items_count"],
            "active_listings": listing_counts.get(addr, 0),
        })

    return {"collections": collections}


@router.get("/onchain/items")
async def list_onchain_items(
    collection: Optional[str] = None,
    user: dict = Depends(get_current_user),
):
    """Return NFTs from the user's connected wallet (filtered to verified collections).
    Falls back to fetching all collection items if no wallet is linked.
    Optionally filter to a single collection via `?collection=<address>`."""
    wallet_conn = await asyncio.to_thread(db.get_wallet_connection, user["id"])
    wallet_addr = wallet_conn["ton_address"] if wallet_conn else None

    if wallet_addr:
        # Fetch only items owned by this user's wallet
        items = await wallet.fetch_wallet_nfts(wallet_addr)
        if collection:
            items = [i for i in items if i.get("collection_address") == collection]
    elif collection:
        verified = await wallet.get_verified_collections()
        if collection not in verified:
            raise HTTPException(status_code=400, detail="Unknown or unsupported collection")
        items = await wallet.fetch_collection_items(collection)
    else:
        # No wallet connected, no collection filter — return empty
        items = []

    def check_listings():
        conn = db.get_connection()
        processed = []
        for item in items:
            addr = item["address"]
            
            # Check owner
            owner_row = conn.execute(
                "SELECT owner_id, status FROM gifts WHERE metadata_json LIKE ?",
                (f'%"{addr}"%',)
            ).fetchone()
            if owner_row:
                item["owner_id"] = owner_row["owner_id"]
                item["gift_status"] = owner_row["status"]
            else:
                item["owner_id"] = None
                item["gift_status"] = None

            # Check listing
            row = conn.execute(
                "SELECT ml.id as listing_id, ml.price_ton, ml.seller_id, ml.status as listing_status "
                "FROM marketplace_listings ml "
                "JOIN gifts g ON ml.gift_id = g.id "
                "WHERE ml.status = 'active' AND g.metadata_json LIKE ?",
                (f'%"{addr}"%',)
            ).fetchone()
            if row:
                item["listing"] = {
                    "listing_id": row["listing_id"],
                    "price_ton": row["price_ton"],
                    "seller_id": row["seller_id"],
                    "status": row["listing_status"],
                }
            else:
                item["listing"] = None
            processed.append(item)
        return processed

    processed_items = await asyncio.to_thread(check_listings)
    return {"items": processed_items}


@router.post("/onchain/list", response_model=StatusResponse)
async def list_onchain_item(
    request: ListOnchainGiftRequest,
    user: dict = Depends(get_current_user),
):
    """Import an onchain item into the gifts database and list it on the marketplace."""
    if await asyncio.to_thread(db.is_emergency_stop):
        raise HTTPException(status_code=503, detail="System under maintenance")

    addr = request.address
    price_ton = request.price_ton
    name = request.name
    image = request.image
    description = request.description

    # Fetch public NFTs outside database transaction to avoid holding the write lock during network I/O
    public_nfts = await wallet.fetch_onchain_gifts()
    public_nft_addresses = {nft["address"] for nft in public_nfts}
    public_nfts_by_addr = {nft["address"]: nft for nft in public_nfts}
    verified_collections = await wallet.get_verified_collections()

    # Determine the NFT's collection (from the public wallet listing if known, else from stored metadata)
    collection_address = ""
    collection_name = ""
    public_nft = public_nfts_by_addr.get(addr)
    if public_nft:
        collection_address = public_nft.get("collection_address", "")
        collection_name = public_nft.get("collection_name", "")
    if collection_address not in verified_collections:
        raise HTTPException(
            status_code=400,
            detail="This NFT's collection is not verified (no instance found in the verification wallet) and cannot be listed.",
        )

    def process_onchain_listing():
        conn = db.get_connection()
        try:
            with conn:
                if not conn.in_transaction:
                    conn.execute("BEGIN IMMEDIATE")

                # Check if gift already exists in DB
                row = conn.execute("SELECT id, owner_id, status FROM gifts WHERE metadata_json LIKE ?", (f'%"{addr}"%',)).fetchone()
                if row:
                    gift_id = row["id"]
                    # If it exists, user must be the current owner and it must be in the user's wallet
                    if row["owner_id"] != user["id"]:
                        return False, "You do not own this NFT or it has already been claimed by someone else."
                    if row["status"] != "onchain_wallet":
                        return False, f"Gift is not in a listable state (current status: {row['status']})."
                else:
                    if addr not in public_nft_addresses:
                        return False, "This NFT is not available for claiming/listing from the public wallet."
                    import hashlib
                    import json
                    tg_gift_id = int(hashlib.md5(addr.encode()).hexdigest()[:15], 16)
                    meta = {
                        "onchain_address": addr,
                        "image": image,
                        "description": description,
                        "collection_address": collection_address,
                        "collection_name": collection_name or ("Vice Cream" if "ViceCream" in name else "Onchain Collection"),
                    }
                    conn.execute(
                        """INSERT INTO gifts
                           (telegram_gift_id, owner_id, sender_id, sender_name_hidden,
                            telegram_message_id, sticker_file_id, sticker_emoji,
                            stars_amount, convert_stars, upgrade_stars,
                            is_limited, limited_per_user, is_sold_out,
                            title, metadata_json, status)
                           VALUES (?, ?, NULL, 0, NULL, NULL, NULL, NULL, NULL, NULL, 0, 0, 0, ?, ?, 'onchain_wallet')""",
                        (tg_gift_id, user["id"], name, json.dumps(meta))
                     )
                    gift_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]

                # Check if there is an active/pending_escrow listing already for this gift
                existing_listing = conn.execute(
                    "SELECT id FROM marketplace_listings WHERE gift_id = ? AND status IN ('active', 'pending_escrow')",
                    (gift_id,)
                ).fetchone()
                if existing_listing:
                    return False, "This item is already listed for sale."

                # Create marketplace listing
                conn.execute(
                    "INSERT INTO marketplace_listings (gift_id, seller_id, price_ton, status) "
                    "VALUES (?, ?, ?, 'pending_escrow')",
                    (gift_id, user["id"], price_ton)
                )
                return True, f"Successfully listed {name} for {price_ton} TON!"
        except Exception as e:
            logger.error("Error creating onchain listing: %s", e)
            return False, f"Database error: {e}"

    success, msg = await asyncio.to_thread(process_onchain_listing)
    if not success:
        raise HTTPException(status_code=400, detail=msg)

    return StatusResponse(
        ok=True,
        message=msg
    )


# ── User On-chain Derived Wallet Simulation Endpoints ───────────────

@router.get("/onchain/my-inventory")
async def list_my_onchain_inventory(
    user: dict = Depends(get_current_user),
):
    """Retrieve all on-chain gifts owned by the user's derived wallet."""
    import json
    def get_inventory():
        conn = db.get_connection()
        rows = conn.execute(
            "SELECT * FROM gifts WHERE owner_id = ? AND status = 'onchain_wallet' ORDER BY id DESC",
            (user["id"],)
        ).fetchall()
        return db.rows_to_dicts(rows)
        
    inventory = await asyncio.to_thread(get_inventory)
    verified_collections = await wallet.get_verified_collections()
    processed = []
    for g in inventory:
        meta = {}
        try:
            meta = json.loads(g.get("metadata_json") or "{}")
        except Exception:
            pass
        collection_address = meta.get("collection_address", "")
        # Only show NFTs whose collection has at least one instance in the verification wallet
        if collection_address not in verified_collections:
            continue
        processed.append({
            "id": g["id"],
            "name": g["title"],
            "address": meta.get("onchain_address", ""),
            "image": meta.get("image", ""),
            "description": meta.get("description", ""),
            "collection_address": collection_address,
            "collection_name": meta.get("collection_name", "")
        })
    return {"inventory": processed}


class ClaimOnchainGiftRequest(BaseModel):
    address: str
    name: str
    image: Optional[str] = None
    description: Optional[str] = None


@router.post("/onchain/claim", response_model=StatusResponse)
async def claim_onchain_gift(
    request: ClaimOnchainGiftRequest,
    user: dict = Depends(get_current_user),
):
    """Claim/import an NFT from the public wallet UQAV... into user's derived wallet."""
    import json
    addr = request.address

    # Fetch public NFTs outside database transaction to avoid holding the write lock during network I/O
    public_nfts = await wallet.fetch_onchain_gifts()
    public_nfts_by_addr = {nft["address"]: nft for nft in public_nfts}

    public_nft = public_nfts_by_addr.get(addr)
    if not public_nft:
        raise HTTPException(status_code=400, detail="This NFT is not available for claiming from the public wallet.")

    collection_address = public_nft.get("collection_address", "")
    collection_name = public_nft.get("collection_name", "")

    def do_claim_transactional():
        conn = db.get_connection()
        try:
            with conn:
                if not conn.in_transaction:
                    conn.execute("BEGIN IMMEDIATE")
                
                # Double-check inside transaction
                existing = conn.execute("SELECT id, owner_id, status FROM gifts WHERE metadata_json LIKE ?", (f'%"{addr}"%',)).fetchone()
                if existing:
                    if existing["owner_id"] == user["id"]:
                        return False, "You already own this NFT in your wallet."
                    else:
                        return False, "This NFT is already claimed by another wallet."
                
                import hashlib
                tg_gift_id = int(hashlib.md5(addr.encode()).hexdigest()[:15], 16)
                meta = {
                    "onchain_address": addr,
                    "image": request.image,
                    "description": request.description,
                    "collection_address": collection_address,
                    "collection_name": collection_name or ("Vice Cream" if "ViceCream" in request.name else "Onchain Collection"),
                }
                
                conn.execute(
                    """INSERT INTO gifts
                       (telegram_gift_id, owner_id, sender_id, sender_name_hidden,
                        telegram_message_id, sticker_file_id, sticker_emoji,
                        stars_amount, convert_stars, upgrade_stars,
                        is_limited, limited_per_user, is_sold_out,
                        title, metadata_json, status)
                       VALUES (?, ?, NULL, 0, NULL, NULL, NULL, NULL, NULL, NULL, 0, 0, 0, ?, ?, 'onchain_wallet')""",
                    (tg_gift_id, user["id"], request.name, json.dumps(meta))
                )
                return True, f"NFT {request.name} successfully claimed into your derived wallet!"
        except Exception as e:
            logger.error("Error claiming onchain gift: %s", e)
            return False, f"Database error: {e}"

    success, msg = await asyncio.to_thread(do_claim_transactional)
    if not success:
        raise HTTPException(status_code=400, detail=msg)
    return StatusResponse(ok=True, message=msg)


@router.post("/onchain/transfer-to-escrow", response_model=StatusResponse)
async def transfer_to_escrow(
    listing_id: int,
    user: dict = Depends(get_current_user),
):
    """
    Simulate transferring the NFT from the user's wallet to the project's escrow wallet.
    Once transferred, the marketplace listing status is updated to 'active'.
    """
    def do_transfer():
        conn = db.get_connection()
        try:
            with conn:
                if not conn.in_transaction:
                    conn.execute("BEGIN IMMEDIATE")
                
                row = conn.execute("SELECT * FROM marketplace_listings WHERE id = ?", (listing_id,)).fetchone()
                if not row:
                    return False, "Listing not found"
                listing = dict(row)
                
                if listing["seller_id"] != user["id"]:
                    return False, "Not your listing"
                
                if listing["status"] != "pending_escrow":
                    return False, "Listing is not pending escrow"
                
                gift_row = conn.execute("SELECT * FROM gifts WHERE id = ?", (listing["gift_id"],)).fetchone()
                if not gift_row:
                    return False, "Gift not found"
                gift = dict(gift_row)
                
                if gift["owner_id"] != user["id"] or gift["status"] != "onchain_wallet":
                    return False, "You do not own this NFT in your wallet"
                
                conn.execute("UPDATE gifts SET owner_id = 0, status = 'escrow_wallet' WHERE id = ?", (gift["id"],))
                conn.execute("UPDATE marketplace_listings SET status = 'active' WHERE id = ?", (listing_id,))
                return True, "Successfully transferred NFT to Project Escrow. Listing is now active!"
        except Exception as e:
            return False, f"DB error: {e}"

    success, msg = await asyncio.to_thread(do_transfer)
    if not success:
        raise HTTPException(status_code=400, detail=msg)
    return StatusResponse(ok=True, message=msg)


@router.get("/onchain/payment-link")
async def get_onchain_payment_link(
    listing_id: int,
    user: dict = Depends(get_current_user),
):
    """
    Build a `ton://transfer/...` deeplink (with a memo identifying the listing
    and buyer) so the buyer's wallet app can pre-fill the on-chain payment to
    the project escrow wallet for the listed NFT's price.
    """
    from decimal import Decimal

    if not config.PROJECT_WALLET_ADDRESS:
        raise HTTPException(status_code=503, detail="Project wallet is not configured")

    def get_listing():
        conn = db.get_connection()
        row = conn.execute(
            "SELECT ml.*, g.title FROM marketplace_listings ml "
            "JOIN gifts g ON ml.gift_id = g.id "
            "WHERE ml.id = ? AND ml.status = 'active'",
            (listing_id,)
        ).fetchone()
        return db.row_to_dict(row)

    listing = await asyncio.to_thread(get_listing)
    if not listing:
        raise HTTPException(status_code=404, detail="Active listing not found")
    if listing["seller_id"] == user["id"]:
        raise HTTPException(status_code=400, detail="You cannot buy your own listing")

    amount_nano = str(int(Decimal(listing["price_ton"]) * Decimal(10 ** 9)))
    memo = f"HM-onchain-{listing_id}-{user['id']}"
    link = wallet.build_ton_payment_deeplink(config.PROJECT_WALLET_ADDRESS, amount_nano, memo)

    return {
        "address": config.PROJECT_WALLET_ADDRESS,
        "amount_nano": amount_nano,
        "amount_ton": listing["price_ton"],
        "memo": memo,
        "deeplink": link,
    }


@router.post("/onchain/buy-via-wallet", response_model=StatusResponse)
async def buy_onchain_via_wallet(
    listing_id: int,
    user: dict = Depends(get_current_user),
):
    """
    Buy an on-chain NFT listing using the buyer's derived on-chain TON wallet balance.
    Transfers NFT from Project Escrow directly to the buyer's wallet.
    """
    if await asyncio.to_thread(db.is_emergency_stop):
        raise HTTPException(status_code=503, detail="System under maintenance")

    from decimal import Decimal
    import json

    def process_onchain_buy():
        conn = db.get_connection()
        try:
            with conn:
                if not conn.in_transaction:
                    conn.execute("BEGIN IMMEDIATE")
                
                listing_row = conn.execute(
                    "SELECT * FROM marketplace_listings WHERE id = ? AND status = 'active'",
                    (listing_id,)
                ).fetchone()
                if not listing_row:
                    return False, "Active listing not found"
                
                listing = dict(listing_row)
                seller_id = listing["seller_id"]
                gift_id = listing["gift_id"]
                price_ton = Decimal(listing["price_ton"])
                
                if user["id"] == seller_id:
                    return False, "You cannot buy your own listing"
                
                buyer_row = conn.execute("SELECT onchain_balance_ton FROM users WHERE id = ?", (user["id"],)).fetchone()
                if not buyer_row:
                    return False, "Buyer not found"
                buyer_bal = Decimal(buyer_row["onchain_balance_ton"] or "0")
                if buyer_bal < price_ton:
                    return False, "Insufficient on-chain wallet balance"
                
                seller_row = conn.execute("SELECT onchain_balance_ton FROM users WHERE id = ?", (seller_id,)).fetchone()
                if not seller_row:
                    return False, "Seller not found"
                seller_bal = Decimal(seller_row["onchain_balance_ton"] or "0")
                
                new_buyer_bal = str(buyer_bal - price_ton)
                new_seller_bal = str(seller_bal + price_ton)
                conn.execute("UPDATE users SET onchain_balance_ton = ? WHERE id = ?", (new_buyer_bal, user["id"]))
                conn.execute("UPDATE users SET onchain_balance_ton = ? WHERE id = ?", (new_seller_bal, seller_id))
                
                conn.execute("UPDATE gifts SET owner_id = ?, status = 'onchain_wallet' WHERE id = ?", (user["id"], gift_id))
                conn.execute("UPDATE marketplace_listings SET status = 'sold' WHERE id = ?", (listing_id,))
                
                conn.execute(
                    "INSERT INTO transactions (user_id, type, amount, reference_id, metadata_json) "
                    "VALUES (?, 'onchain_buy', ?, ?, ?)",
                    (user["id"], f"-{price_ton}", gift_id, json.dumps({"address": listing["id"]}))
                )
                conn.execute(
                    "INSERT INTO transactions (user_id, type, amount, reference_id, metadata_json) "
                    "VALUES (?, 'onchain_sell', ?, ?, ?)",
                    (seller_id, f"+{price_ton}", gift_id, json.dumps({"address": listing["id"]}))
                )
                return True, "Purchase successful! NFT transferred to your wallet."
        except Exception as e:
            return False, f"DB error: {e}"

    success, msg = await asyncio.to_thread(process_onchain_buy)
    if not success:
        raise HTTPException(status_code=400, detail=msg)
    return StatusResponse(ok=True, message=msg)