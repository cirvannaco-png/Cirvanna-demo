from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "packages"))

from http_observability.tracing import (
    configure_tracing,
    parse_otlp_allowed_hosts,
    parse_otlp_headers,
    require_approved_collector,
    validate_otlp_endpoint,
)


def test_otlp_endpoint_requires_https_and_no_embedded_credentials():
    assert validate_otlp_endpoint("https://collector.internal") == "https://collector.internal/v1/traces"
    assert validate_otlp_endpoint("https://collector.internal/v1/traces") == "https://collector.internal/v1/traces"
    assert validate_otlp_endpoint("https://collector.internal:4318") == "https://collector.internal:4318/v1/traces"
    for invalid in (
        "http://collector.internal",
        "https://" + "user" + ":" + "secret" + "@collector.internal/v1/traces",
        "https://collector.internal/v1/traces?token=secret",
        "https://collector.internal/custom-path",
        "https://collector.internal:0/v1/traces",
        "https://collector.internal:65536/v1/traces",
        "https://collector.internal:not-a-port/v1/traces",
    ):
        with pytest.raises(ValueError):
            validate_otlp_endpoint(invalid)


def test_otlp_headers_are_parsed_without_accepting_duplicates_or_newlines():
    assert parse_otlp_headers("authorization=Bearer%20opaque,x-tenant=cirvanna") == {
        "authorization": "Bearer opaque",
        "x-tenant": "cirvanna",
    }
    for invalid in (
        "authorization",
        "x-token=one,x-token=two",
        "x-token=bad%0Avalue",
        "x-token=%00",
        "x-token=%7F",
        "x-token=" + "a" * 8193,
        "=empty",
    ):
        with pytest.raises(ValueError):
            parse_otlp_headers(invalid)


def test_otlp_collector_must_match_exact_allowlisted_dns_host():
    allowed = parse_otlp_allowed_hosts("collector.internal, traces.example.com.")
    assert allowed == frozenset({"collector.internal", "traces.example.com"})
    require_approved_collector("https://collector.internal/v1/traces", allowed)
    with pytest.raises(ValueError, match="allowlist"):
        require_approved_collector("https://attacker.example/v1/traces", allowed)


def test_otlp_host_allowlist_rejects_wildcards_ports_urls_and_duplicates():
    for invalid in ("", "*.example.com", "collector.internal:4318", "https://collector.internal", "collector.internal,collector.internal"):
        with pytest.raises(ValueError):
            parse_otlp_allowed_hosts(invalid)


def test_tracing_requires_an_explicit_collector_host_allowlist(monkeypatch):
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", "https://collector.internal/v1/traces")
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_ALLOWED_HOSTS", raising=False)
    with pytest.raises(ValueError, match="ALLOWED_HOSTS"):
        configure_tracing("cirvanna-test-service")


def test_tracing_remains_off_without_a_private_collector(monkeypatch):
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", raising=False)
    assert configure_tracing("cirvanna-test-service") is None


def test_invalid_configured_endpoint_fails_closed(monkeypatch):
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", "http://collector.internal/v1/traces")
    with pytest.raises(ValueError):
        configure_tracing("cirvanna-test-service")


def test_exporter_timeout_is_bounded_before_provider_initialization(monkeypatch):
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", "https://collector.internal/v1/traces")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ALLOWED_HOSTS", "collector.internal")
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_TIMEOUT", "31")
    with pytest.raises(ValueError):
        configure_tracing("cirvanna-test-service")
