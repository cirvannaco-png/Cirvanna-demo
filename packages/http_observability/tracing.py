"""Opt-in OTLP tracing with strict endpoint and header validation.

Only the HTTP method, route template, status code and service name are exported.
Request URLs, query strings, headers, bodies, principals, assets and exception
messages are deliberately excluded from span attributes.
"""
from __future__ import annotations

import os
import re
import threading
from urllib.parse import unquote, urlsplit

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace import Tracer

_HEADER_NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,126}$")
_DNS_HOST = re.compile(r"^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)(?:\\.(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?))*$")
_LOCK = threading.Lock()
_PROVIDER: TracerProvider | None = None
_SERVICE: str | None = None


def validate_otlp_endpoint(value: str) -> str:
    """Require an HTTPS collector endpoint with no embedded credentials."""
    endpoint = value.strip()
    parsed = urlsplit(endpoint)
    try:
        port = parsed.port
    except ValueError as exc:
        raise ValueError("OTLP traces endpoint must use a valid TCP port") from exc
    if port is not None and not 1 <= port <= 65535:
        raise ValueError("OTLP traces endpoint port must be between 1 and 65535")
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("OTLP traces endpoint must be an HTTPS URL without credentials, query, or fragment")
    path = parsed.path.rstrip("/")
    if not path:
        path = "/v1/traces"
    elif not path.endswith("/v1/traces"):
        raise ValueError("OTLP traces endpoint path must end in /v1/traces")
    return f"https://{parsed.netloc}{path}"



def parse_otlp_allowed_hosts(value: str) -> frozenset[str]:
    """Parse exact collector DNS hostnames; wildcards and URL fragments are forbidden."""
    hosts: set[str] = set()
    for item in value.split(","):
        host = item.strip().lower().rstrip(".")
        if not host:
            continue
        if not _DNS_HOST.fullmatch(host):
            raise ValueError("OTLP allowed hosts must be exact DNS hostnames without wildcards or ports")
        if host in hosts:
            raise ValueError("duplicate OTLP allowed collector hostnames are not allowed")
        hosts.add(host)
    if not hosts:
        raise ValueError("OTEL_EXPORTER_OTLP_ALLOWED_HOSTS must contain at least one approved collector hostname")
    return frozenset(hosts)


def require_approved_collector(endpoint: str, allowed_hosts: frozenset[str]) -> None:
    """Prevent exporter credentials/spans from being sent to an unapproved HTTPS host."""
    hostname = urlsplit(endpoint).hostname
    if not hostname or hostname.lower().rstrip(".") not in allowed_hosts:
        raise ValueError("OTLP collector hostname is not in the approved host allowlist")

def parse_otlp_headers(value: str) -> dict[str, str]:
    """Parse comma-separated OTLP headers without logging secret values."""
    headers: dict[str, str] = {}
    if not value.strip():
        return headers
    for item in value.split(","):
        if "=" not in item:
            raise ValueError("OTLP headers must use comma-separated key=value pairs")
        key, raw_value = item.split("=", 1)
        key = key.strip().lower()
        decoded = unquote(raw_value.strip())
        if (
            not _HEADER_NAME.fullmatch(key)
            or not decoded
            or len(decoded) > 8192
            or any(ord(char) < 0x20 or ord(char) == 0x7F for char in decoded)
        ):
            raise ValueError("OTLP header name or value is invalid")

        if key in headers:
            raise ValueError("duplicate OTLP header names are not allowed")
        headers[key] = decoded
    return headers


def configure_tracing(service: str) -> Tracer | None:
    """Configure one bounded, batch OTLP exporter per service process.

    Tracing stays disabled when no collector endpoint is configured. Supplying
    an invalid endpoint or exporter configuration fails application startup
    instead of silently dropping telemetry.
    """
    global _PROVIDER, _SERVICE
    endpoint = os.getenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", "").strip()
    if not endpoint:
        return None
    endpoint = validate_otlp_endpoint(endpoint)
    allowed_hosts = parse_otlp_allowed_hosts(os.getenv("OTEL_EXPORTER_OTLP_ALLOWED_HOSTS", ""))
    require_approved_collector(endpoint, allowed_hosts)
    headers = parse_otlp_headers(os.getenv("OTEL_EXPORTER_OTLP_HEADERS", ""))
    try:
        timeout = float(os.getenv("OTEL_EXPORTER_OTLP_TIMEOUT", "5"))
    except ValueError as exc:
        raise ValueError("OTEL_EXPORTER_OTLP_TIMEOUT must be numeric") from exc
    if not 1 <= timeout <= 30:
        raise ValueError("OTEL_EXPORTER_OTLP_TIMEOUT must be between 1 and 30 seconds")

    with _LOCK:
        if _PROVIDER is not None:
            if _SERVICE != service:
                raise RuntimeError("one OTLP service identity is permitted per process")
            return trace.get_tracer(service)

        provider = TracerProvider(resource=Resource.create({"service.name": service}))
        exporter = OTLPSpanExporter(endpoint=endpoint, headers=headers, timeout=timeout)
        provider.add_span_processor(BatchSpanProcessor(exporter))
        trace.set_tracer_provider(provider)
        _PROVIDER = provider
        _SERVICE = service
        return trace.get_tracer(service)
