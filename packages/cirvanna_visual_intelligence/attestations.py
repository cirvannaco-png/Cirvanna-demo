"""Shared canonical JSON and Ed25519 verification for CVI attestations.

Private signing keys stay in trusted governance services. Consumers receive only
public keys from separately managed runtime configuration.
"""
from __future__ import annotations

import base64
import binascii
import json
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey


def canonical_json(value: dict[str, Any]) -> bytes:
    if not isinstance(value, dict):
        raise ValueError("attested payload must be a JSON object")
    try:
        return json.dumps(
            value,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise ValueError("attested payload is not canonical JSON data") from exc


def signed_payload(value: dict[str, Any]) -> bytes:
    """Return the canonical payload with its detached signature field omitted."""
    if not isinstance(value, dict):
        raise ValueError("signed attestation must be a JSON object")
    return canonical_json({key: item for key, item in value.items() if key != "signature_base64"})


def verify_ed25519_signature(payload: bytes, signature_b64: str, public_key_b64: str) -> None:
    """Verify a detached Ed25519 signature using a trusted raw public key."""
    if not isinstance(payload, bytes):
        raise ValueError("signed payload must be bytes")
    if not isinstance(signature_b64, str) or not isinstance(public_key_b64, str):
        raise ValueError("Ed25519 signature and public key must be base64 strings")
    try:
        public_key = base64.b64decode(public_key_b64, validate=True)
        signature = base64.b64decode(signature_b64, validate=True)
        if len(public_key) != 32 or len(signature) != 64:
            raise ValueError("invalid Ed25519 key or signature length")
        Ed25519PublicKey.from_public_bytes(public_key).verify(signature, payload)
    except (ValueError, binascii.Error, InvalidSignature) as exc:
        raise ValueError("Ed25519 signature verification failed") from exc
