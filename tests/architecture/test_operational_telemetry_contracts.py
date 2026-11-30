from __future__ import annotations

import ast
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
SERVICES = (
    "marketplace-bff",
    "commerce-service",
    "privacy-governance-service",
)


def test_critical_services_install_the_shared_observability_contract():
    for service in SERVICES:
        source = ROOT / "services" / service / "app" / "main.py"
        module = ROOT / "services" / service / "app" / "observability.py"
        text = source.read_text(encoding="utf-8")
        module_text = module.read_text(encoding="utf-8")
        ast.parse(text, filename=str(source))
        ast.parse(module_text, filename=str(module))
        assert "from app.observability import install_observability" in text
        calls = [
            node for node in ast.walk(ast.parse(text, filename=str(source)))
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "install_observability"
        ]
        assert len(calls) == 1
        assert len(calls[0].args) >= 2
        assert ast.unparse(calls[0].args[0]) == "app"
        assert ast.unparse(calls[0].args[1]) == "SERVICE"
        shared = ROOT / "packages" / "http_observability" / "observability.py"
        shared_text = shared.read_text(encoding="utf-8")
        assert '"/internal/metrics"' in shared_text


def test_http_telemetry_excludes_high_risk_request_content():
    wrapper = (ROOT / "services" / "marketplace-bff" / "app" / "observability.py").read_text(encoding="utf-8")
    module = (ROOT / "packages" / "http_observability" / "observability.py").read_text(encoding="utf-8")
    assert "request.body" not in module
    assert "request.url" not in module
    assert "request.query_params" not in module
    assert '"user_id"' not in module
    assert '"asset_id"' not in module
    assert "OBSERVABILITY_METRICS_TOKEN" in module
    assert "http_server_request_duration_seconds_bucket" in module
    assert "install_observability" in wrapper
