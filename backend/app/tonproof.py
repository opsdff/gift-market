"""
TonConnect ton_proof helpers — issuing challenge payloads and verifying the
ed25519 signature a connected wallet returns, per the TON Connect spec
(https://docs.ton.org/develop/dapps/ton-connect/sign).
"""

import base64
import hashlib
import hmac
import logging
import secrets
import struct
import time
from typing import Optional

from nacl.exceptions import BadSignatureError
from nacl.signing import VerifyKey

from . import config

logger = logging.getLogger(__name__)

_PROOF_PREFIX = b"ton-proof-item-v2/"
_CONNECT_PREFIX = b"ton-connect"
_PAYLOAD_TTL_SECONDS = 600


def generate_payload(user_id: int) -> str:
    """Issue a signed, short-lived challenge payload for the client to pass to the wallet."""
    ts = int(time.time())
    nonce = secrets.token_hex(8)
    sig = hmac.new(
        config.MASTER_SEED.encode(),
        f"{user_id}:{ts}:{nonce}".encode(),
        hashlib.sha256,
    ).hexdigest()[:24]
    return f"{ts}.{nonce}.{sig}"


def validate_payload(user_id: int, payload: str) -> bool:
    """Check that a payload was issued by us, for this user, and hasn't expired."""
    try:
        ts_str, nonce, sig = payload.split(".")
        ts = int(ts_str)
        if abs(time.time() - ts) > _PAYLOAD_TTL_SECONDS:
            return False
        expected = hmac.new(
            config.MASTER_SEED.encode(),
            f"{user_id}:{ts}:{nonce}".encode(),
            hashlib.sha256,
        ).hexdigest()[:24]
        return hmac.compare_digest(sig, expected)
    except (ValueError, AttributeError):
        return False


def verify_proof(address: str, public_key_hex: str, proof: dict) -> bool:
    """
    Verify a TonConnect ton_proof signature.

    `address` is "<workchain>:<hash_hex>", `public_key_hex` is the wallet's
    ed25519 public key (hex), and `proof` is the {timestamp, domain, signature,
    payload} object returned by the wallet via TonConnect.
    """
    try:
        timestamp = int(proof["timestamp"])
        if abs(time.time() - timestamp) > config.TON_PROOF_MAX_AGE_SECONDS:
            logger.warning("ton_proof rejected: timestamp out of range")
            return False

        domain = proof["domain"]["value"]
        if config.TONCONNECT_ALLOWED_DOMAINS and domain not in config.TONCONNECT_ALLOWED_DOMAINS:
            logger.warning("ton_proof rejected: domain %s not allowed", domain)
            return False

        workchain_str, hash_hex = address.split(":")
        workchain = int(workchain_str)
        addr_hash = bytes.fromhex(hash_hex)
        if len(addr_hash) != 32:
            return False

        domain_bytes = domain.encode("utf-8")

        message = bytearray()
        message += _PROOF_PREFIX
        message += struct.pack("<i", workchain)
        message += addr_hash
        message += struct.pack("<I", len(domain_bytes))
        message += domain_bytes
        message += struct.pack("<Q", timestamp)
        message += proof["payload"].encode("utf-8")

        message_hash = hashlib.sha256(bytes(message)).digest()

        full_message = bytearray()
        full_message += bytes([0xFF, 0xFF])
        full_message += _CONNECT_PREFIX
        full_message += message_hash

        final_hash = hashlib.sha256(bytes(full_message)).digest()

        signature = base64.b64decode(proof["signature"])
        verify_key = VerifyKey(bytes.fromhex(public_key_hex))
        verify_key.verify(final_hash, signature)
        return True
    except (BadSignatureError, KeyError, ValueError, TypeError) as e:
        logger.warning("ton_proof verification failed: %s", e)
        return False
    except Exception:
        logger.exception("Unexpected error verifying ton_proof")
        return False


def deposit_memo(user_id: int) -> str:
    """Per-user memo string used to match incoming/outgoing project-wallet TON transfers."""
    return f"HM-{user_id}"


def project_wallet_info(user_id: Optional[int] = None) -> dict:
    info = {"address": config.PROJECT_WALLET_ADDRESS}
    if user_id is not None:
        info["memo"] = deposit_memo(user_id)
    return info
