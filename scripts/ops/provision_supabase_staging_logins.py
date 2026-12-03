#!/usr/bin/env python3
"""Fail-closed target guard for the approved Cirvanna Supabase staging project."""
from __future__ import annotations
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

EXPECTED_PROJECT_REF = "opmfudcofezmatqqsfho"
EXPECTED_DATABASE_HOST = f"db.{EXPECTED_PROJECT_REF}.supabase.co"
SQL_FILE = Path(__file__).resolve().parents[2] / "services/supabase-operations/provision-staging-service-logins.sql"

def connection_environment(environ: dict[str, str]) -> dict[str, str]:
    if environ.get("CIRVANNA_EXPECTED_SUPABASE_PROJECT_REF") != EXPECTED_PROJECT_REF:
        raise ValueError("expected project ref does not identify the approved staging project")
    raw = environ.get("STAGING_DATABASE_URL", "")
    if not raw:
        raise ValueError("STAGING_DATABASE_URL is required")
    parsed = urlsplit(raw)
    if parsed.scheme not in ("postgres", "postgresql") or parsed.hostname != EXPECTED_DATABASE_HOST:
        raise ValueError("database URL host does not match the approved staging project")
    if parsed.path != "/postgres" or not parsed.username or not parsed.password or parsed.fragment:
        raise ValueError("database URL must contain the expected database and operator credentials")
    options = dict(item.split("=", 1) for item in parsed.query.split("&") if "=" in item)
    if options.get("sslmode") not in ("require", "verify-full"):
        raise ValueError("database connection must explicitly require TLS")
    env = dict(environ)
    env.pop("STAGING_DATABASE_URL", None)
    env.update({
        "PGHOST": EXPECTED_DATABASE_HOST,
        "PGPORT": str(parsed.port or 5432),
        "PGDATABASE": "postgres",
        "PGUSER": unquote(parsed.username),
        "PGPASSWORD": unquote(parsed.password),
        "PGSSLMODE": options["sslmode"],
    })
    return env

def main() -> int:
    try:
        env = connection_environment(dict(os.environ))
    except (ValueError, UnicodeError) as exc:
        print(f"Refusing database provisioning: {exc}", file=sys.stderr)
        return 2
    if not SQL_FILE.is_file():
        print("Refusing database provisioning: SQL procedure is missing", file=sys.stderr)
        return 2
    return subprocess.run(
        ["psql", "-X", "--set=ON_ERROR_STOP=1", "--file", str(SQL_FILE)],
        env=env, check=False,
    ).returncode

if __name__ == "__main__":
    raise SystemExit(main())
