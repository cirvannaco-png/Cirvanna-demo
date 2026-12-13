#!/usr/bin/env python3
"""Black-box, fail-closed REL-11 staging preflight for the deployed Marketplace BFF.

This probe intentionally performs no account creation, checkout, payment, mutation,
or data seeding. It proves the deployed service's readiness contract and verifies
that protected customer routes reject anonymous requests before any commerce work.
It is necessary evidence, not the complete authenticated shopper-journey acceptance.
"""
from __future__ import annotations

import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def request(base: str, path: str, method: str = "GET", payload: bytes | None = None):
    headers = {"Accept": "application/json, text/html"}
    if payload is not None:
        headers["Content-Type"] = "application/json"
    req = Request(base + path, data=payload, headers=headers, method=method)
    try:
        with build_opener(NoRedirect).open(req, timeout=15) as response:
            return response.status, {k.lower(): v for k, v in response.headers.items()}, response.read(2_000_001)
    except HTTPError as exc:
        return exc.code, {k.lower(): v for k, v in exc.headers.items()}, exc.read(2_000_001)
    except (URLError, TimeoutError, OSError) as exc:
        return 0, {}, str(exc).encode("utf-8", "replace")[:500]


def has_no_store(headers: dict[str, str]) -> bool:
    """Check normalized HTTP response headers for the private cache boundary."""
    directives = headers.get("cache-control", "").split(",")
    return any(item.strip().split("=", 1)[0].casefold() == "no-store" for item in directives)


def main() -> int:
    raw = os.environ.get("REL11_STAGING_BASE_URL", "").strip()
    parsed = urlsplit(raw)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or parsed.path not in {"", "/"}
    ):
        print("REL11_STAGING_BASE_URL must be an HTTPS origin with no credentials, path, query or fragment.", file=sys.stderr)
        return 2

    base = raw.rstrip("/")
    origin = f"https://{parsed.netloc}"
    candidate = os.environ.get("REL11_CANDIDATE_SHA", "").strip()
    if not re.fullmatch(r"[0-9a-f]{40}", candidate):
        print("REL11_CANDIDATE_SHA must be the exact 40-character candidate commit SHA.", file=sys.stderr)
        return 2

    checks: list[dict[str, object]] = []

    def add(name: str, ok: bool, status: int, detail: str):
        checks.append({"name": name, "passed": bool(ok), "http_status": status, "detail": detail})
        print(f"{'PASS' if ok else 'FAIL'} {name}: HTTP {status} — {detail}")

    status, headers, body = request(base, "/health")
    try:
        health = json.loads(body)
    except (ValueError, TypeError):
        health = {}
    add("health", status == 200 and health.get("status") == "alive" and health.get("service") == "cirvanna-marketplace-bff",
        status, "service identity and liveness response")

    status, headers, body = request(base, "/auth/providers")
    try:
        providers = json.loads(body)
    except (ValueError, TypeError):
        providers = {}
    provider_ok = (
        status == 200
        and providers.get("email_otp") is True
        and isinstance(providers.get("web"), list)
        and set(providers["web"]) == {"google", "apple", "microsoft"}
        and providers.get("microsoft_provider_id") == "azure"
    )
    add("auth-provider-contract", provider_ok, status, "email OTP and Google/Apple/Microsoft provider contract")
    add("auth-provider-cache-boundary", has_no_store(headers),
        status, "authentication metadata is not cacheable")

    status, headers, body = request(base, "/")
    page = body.decode("utf-8", "replace")
    page_ok = (
        status == 200
        and 'id="aiDiscoveryResults"' in page
        and 'data-auth-provider="google"' in page
        and 'data-auth-provider="apple"' in page
        and 'data-auth-provider="microsoft"' in page
        and 'id="commerceToken"' not in page
        and "allowDeveloperTokenInput" not in page
        and has_no_store(headers)
        and "default-src 'self'" in headers.get("content-security-policy", "")
        and headers.get("x-content-type-options", "").lower() == "nosniff"
    )
    add("marketplace-page-security-contract", page_ok, status,
        "same-origin page, no shopper-pasted token field, CSP, no-store and nosniff")

    status, headers, body = request(base, "/ready")
    try:
        readiness = json.loads(body)
        if isinstance(readiness, dict) and isinstance(readiness.get("detail"), dict):
            readiness = readiness["detail"]
    except (ValueError, TypeError):
        readiness = {}
    ready_ok = (
        status == 200
        and readiness.get("ready") is True
        and readiness.get("catalog_ready") is True
        and readiness.get("commerce_ready") is True
        and isinstance(readiness.get("auth"), dict)
        and readiness["auth"].get("ready") is True
        and readiness["auth"].get("database_ready") is True
        and readiness["auth"].get("jwks_ready") is True
        and readiness["auth"].get("email_delivery_verified") is True
        and all(readiness["auth"].get("providers", {}).get(k) is True for k in ("google", "apple", "microsoft"))
    )
    add("full-dependency-readiness", ready_ok, status,
        "BFF, Catalog, Commerce, auth DB/RLS, JWKS, email delivery and all identity providers")

    # Anonymous requests must be rejected before Commerce proxying. No cookie or
    # Authorization header is sent; the checkout probe sends only an empty object.
    status, headers, _ = request(base, "/api/commerce/marketplace/offers")
    add("anonymous-marketplace-denied", status == 401 and has_no_store(headers),
        status, "no bearer token accepted; response is private/no-store")

    status, headers, _ = request(base, "/api/commerce/cart")
    add("anonymous-cart-denied", status == 401 and has_no_store(headers), status,
        "cart access requires verified shopper identity and a private/no-store response")

    status, headers, _ = request(base, "/api/commerce/checkout", "POST", b"{}")
    add("anonymous-checkout-denied", status == 401 and has_no_store(headers),
        status, "checkout rejected before purchase authorization or provider interaction")

    passed = all(bool(item["passed"]) for item in checks)
    evidence = {
        "gate": "REL-11",
        "probe": "deployed-staging-blackbox-preflight",
        "candidate_sha": candidate,
        "staging_origin": origin,
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "passed": passed,
        "checks_passed": sum(bool(item["passed"]) for item in checks),
        "checks_total": len(checks),
        "checks": checks,
        "scope_note": (
            "Preflight only. Does not prove authenticated shopper signup/login, consent persistence, "
            "CAL candidate authorization, successful test-mode checkout, payment webhook reconciliation, "
            "order persistence, or browser E2E. REL-11 must remain blocked until those are exercised "
            "against the exact deployed candidate with redacted evidence."
        ),
    }
    output = Path(os.environ.get("REL11_EVIDENCE_PATH", "rel11-staging-preflight.json"))
    output.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print(f"Evidence written to {output}")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
