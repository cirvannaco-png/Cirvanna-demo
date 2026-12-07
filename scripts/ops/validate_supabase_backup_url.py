#!/usr/bin/env python3
"""Fail-closed validation for the Supabase logical-backup connection URI."""

from __future__ import annotations

import os
import sys
from urllib.parse import parse_qs, urlsplit


_ALLOWED_TLS_MODES = {"require", "verify-ca", "verify-full"}


def validate_database_url(value: str) -> None:
    """Validate URI shape and reject any explicit TLS downgrade."""
    if not value:
        raise ValueError("database connection URL is missing")

    try:
        parsed = urlsplit(value)
        query = parse_qs(parsed.query, keep_blank_values=True)
    except ValueError as exc:
        raise ValueError("database connection URL is malformed") from exc

    if parsed.scheme not in {"postgres", "postgresql"} or not parsed.hostname:
        raise ValueError("database connection URL must be a PostgreSQL URI with a host")

    ssl_modes = [
        mode
        for key, values in query.items()
        if key.lower() == "sslmode"
        for mode in values
    ]
    if len(ssl_modes) > 1:
        raise ValueError("database connection URL must not contain duplicate sslmode parameters")
    if ssl_modes and ssl_modes[0].lower() not in _ALLOWED_TLS_MODES:
        raise ValueError("database connection URL explicitly permits an insecure TLS mode")


def main() -> int:
    try:
        validate_database_url(os.environ.get("SUPABASE_DB_URL", ""))
    except ValueError as exc:
        # Never include the connection URI or its credentials in diagnostics.
        print(f"::error::{exc}", file=sys.stderr)
        return 1
    print("Supabase backup connection URI passed TLS downgrade validation.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
