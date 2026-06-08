"""
TON Wallet using pytoniq for HD wallet derivation and blockchain operations.
Currently a scaffold — full pytoniq integration in next iteration.
"""

import hashlib
import hmac
import logging
from typing import Optional

from . import config

logger = logging.getLogger(__name__)


def derive_ton_address(user_id: int) -> str:
    """
    Derive a TON wallet address for a user using HD wallet path.

    Derivation path: m/44'/607'/0'/0/{user_id}
    Master seed from config.MASTER_SEED.

    Currently returns a placeholder address; full pytoniq derivation
    (Ed25519 + BIP39 + TL-B) will be implemented when on-chain is needed.
    """
    # Simple deterministic address derivation for scaffolding
    seed = config.MASTER_SEED or "dev_seed"
    digest = hashlib.sha256(
        f"{seed}:user:{user_id}".encode()
    ).hexdigest()
    # Placeholder — real TON address derivation requires pytoniq Wallet and BOC
    address = f"EQD_{digest[:48]}"
    logger.debug("Derived TON address for user %d: %s", user_id, address[:16])
    return address


async def send_ton_transaction(
    from_user_id: int,
    to_address: str,
    amount_nano: str,
) -> bool:
    """
    Send TON from a user's derived wallet to an external address.

    Args:
        from_user_id: internal app user ID
        to_address: destination TON address
        amount_nano: amount in nanotons (string for precision)

    Returns True on success.
    """
    # TODO: implement pytoniq wallet.send()
    logger.info(
        "TON tx placeholder: user=%d -> %s amount=%s",
        from_user_id, to_address, amount_nano,
    )
    return True


async def get_wallet_balance(user_id: int) -> int:
    """Get TON balance for a user's derived wallet (in nanotons)."""
    # TODO: implement pytoniq wallet.get_balance()
    return 0