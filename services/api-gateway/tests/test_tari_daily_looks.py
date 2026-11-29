from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from npl import NegativePreference, PreferenceSource, TargetType

from app import main


GATEWAY_TOKEN = "integration-gateway-token"
END_USER = "Bearer signed-user-session"


@pytest.fixture(autouse=True)
def active_server_eepl_policy(monkeypatch):
    monkeypatch.setenv("EEPL_POLICY_ID", "adult-market")
    monkeypatch.setenv("EEPL_POLICY_REGISTRY_JSON", json.dumps({
        "adult-market": {
            "policy_version": "adult-v4", "minimum_age": None, "maximum_age": None,
            "allowed_locations": ["Nairobi", "Nairobi, Kenya"],
            "allowed_occasions": ["work", "everyday"],
            "allowed_climates": ["hot_dry", "warm"],
            "required_context": ["location", "occasion", "climate"],
        }
    }))


def request_body():
    return {
        "request_id": "pnelly-daily-001",
        "user_id": "signed-user-42",
        "local_date": "2026-11-05",
        "occasion": "work",
        "climate": "hot_dry",
        "context": {
            "location": "Nairobi, Kenya",
            "occasion": "work",
            "climate": "hot_dry",
            "location_source": "user_declared",
            "location_observed_at": datetime.now(timezone.utc).isoformat(),
            "occasion_source": "user_declared",
            "occasion_observed_at": datetime.now(timezone.utc).isoformat(),
            "climate_source": "user_declared",
            "climate_observed_at": datetime.now(timezone.utc).isoformat(),
        },
        "rotation_seen_item_ids": ["shirt-001"],
        "rotation_cycle_started_at": "2026-11-01",
        "rotation_cycle_number": 2,
        "wardrobe_items": [
            {
                "item_id": "shirt-001",
                "owner_user_id": "signed-user-42",
                "display_name": "Linen shirt",
                "category": "tops",
                "attributes": ["blue", "linen"],
                "status": "active",
            }
        ],
    }


def test_pnelly_gateway_requires_internal_and_verified_end_user_authentication(monkeypatch):
    monkeypatch.setenv("CIRVANNA_API_TOKEN", GATEWAY_TOKEN)
    client = TestClient(main.app)
    assert client.post("/v1/pnelly/daily-looks", json=request_body()).status_code == 401

    response = client.post(
        "/v1/pnelly/daily-looks",
        headers={"Authorization": f"Bearer {GATEWAY_TOKEN}"},
        json=request_body(),
    )
    assert response.status_code == 401


def test_pnelly_gateway_checks_subject_and_uses_only_active_usi_profile(monkeypatch):
    monkeypatch.setenv("CIRVANNA_API_TOKEN", GATEWAY_TOKEN)
    monkeypatch.setenv("NPL_SERVICE_URL", "https://npl.example.test")
    monkeypatch.setenv("NPL_SERVICE_TOKEN", "npl-internal-token-more-than-thirty-two-bytes")
    monkeypatch.setenv("NPL_EVIDENCE_HMAC_SECRET", "npl-evidence-secret-more-than-thirty-two-bytes")
    monkeypatch.setattr(main, "_resolve_verified_subject", lambda _header: "signed-user-42")
    profile = SimpleNamespace(preferences=[
        SimpleNamespace(attribute="color:teal", active=True),
        SimpleNamespace(attribute="style:editorial", active=False),
        SimpleNamespace(attribute="silhouette:relaxed", active=True),
        SimpleNamespace(attribute="culture:declared-context", active=True),
        SimpleNamespace(attribute="occasion:wedding", active=True),
        SimpleNamespace(attribute="coverage:long-sleeves", active=True),
    ])
    observed = {}

    def load_profile(subject, *, allow_without_consent):
        observed["profile_subject"] = subject
        observed["allow_without_consent"] = allow_without_consent
        return profile

    def compose(payload, style_signals, feedback_signals):
        observed["payload"] = payload
        observed["style_signals"] = style_signals
        observed["feedback_signals"] = feedback_signals
        return {
            "schema_version": "1.0",
            "request_id": payload.request_id,
            "mode": "pnelly_wardrobe_daily_looks",
            "recommendation": {
                "look_count": 3,
                "looks": [{"role": role, "item_ids": ["shirt-001"]} for role in ("everyday", "elevated", "explore")],
            },
        }

    monkeypatch.setattr(main, "_load_verified_usi_profile", load_profile)
    monkeypatch.setattr(main, "_load_persisted_npl_preferences", lambda **_kwargs: ())
    monkeypatch.setattr(main, "_load_consent_aware_wardrobe_likes", lambda _subject: {"teal": 0.12, "linen": 0.06})
    monkeypatch.setattr(main, "_pnelly_daily_looks", compose)
    client = TestClient(main.app)
    response = client.post(
        "/v1/pnelly/daily-looks",
        headers={"Authorization": f"Bearer {GATEWAY_TOKEN}", "X-End-User-Authorization": END_USER},
        json=request_body(),
    )
    assert response.status_code == 200, response.text
    assert observed["profile_subject"] == "signed-user-42"
    assert observed["allow_without_consent"] is True
    assert observed["style_signals"] == ["color:teal", "silhouette:relaxed", "culture:declared-context", "occasion:wedding", "coverage:long-sleeves"]
    assert observed["feedback_signals"] == ["feedback:teal", "feedback:linen"]
    assert observed["payload"].rotation_seen_item_ids == ["shirt-001"]
    assert observed["payload"].rotation_cycle_started_at == "2026-11-01"
    assert observed["payload"].rotation_cycle_number == 2
    assert response.json()["mode"] == "pnelly_wardrobe_daily_looks"


def test_pnelly_gateway_rejects_subject_or_wardrobe_scope_mismatch(monkeypatch):
    monkeypatch.setenv("CIRVANNA_API_TOKEN", GATEWAY_TOKEN)
    client = TestClient(main.app)
    monkeypatch.setattr(main, "_resolve_verified_subject", lambda _header: "signed-user-42")
    headers = {
        "Authorization": f"Bearer {GATEWAY_TOKEN}",
        "X-End-User-Authorization": END_USER,
    }

    body = request_body()
    body["user_id"] = "another-user"
    response = client.post("/v1/pnelly/daily-looks", headers=headers, json=body)
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "REQUEST_SUBJECT_MISMATCH"

    body = request_body()
    body["wardrobe_items"][0]["owner_user_id"] = "another-user"
    response = client.post("/v1/pnelly/daily-looks", headers=headers, json=body)
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "WARDROBE_SUBJECT_MISMATCH"


def test_pnelly_gateway_rejects_non_active_wardrobe_snapshot(monkeypatch):
    monkeypatch.setenv("CIRVANNA_API_TOKEN", GATEWAY_TOKEN)
    monkeypatch.setattr(main, "_resolve_verified_subject", lambda _header: "signed-user-42")
    client = TestClient(main.app)
    body = request_body()
    body["wardrobe_items"][0]["status"] = "archived"
    response = client.post(
        "/v1/pnelly/daily-looks",
        headers={"Authorization": f"Bearer {GATEWAY_TOKEN}", "X-End-User-Authorization": END_USER},
        json=body,
    )
    assert response.status_code == 422


def test_pnelly_filters_explicit_npl_hard_vetoes_from_wardrobe(monkeypatch):
    def persisted_preferences(*, request_id, user_id, product_id, attributes):
        if product_id == "shirt-001":
            return (NegativePreference(
                preference_id="avoid-shirt",
                user_id=user_id,
                target_type=TargetType.ITEM,
                target_value="shirt-001",
                source=PreferenceSource.USER_DECLARED,
            ),)
        if "red" in {value.casefold() for value in attributes}:
            return (NegativePreference(
                preference_id="avoid-red",
                user_id=user_id,
                target_type=TargetType.ATTRIBUTE,
                target_value="red",
                source=PreferenceSource.USER_DECLARED,
            ),)
        return ()

    monkeypatch.setattr(main, "_load_persisted_npl_preferences", persisted_preferences)
    items = [
        {"item_id": "shirt-001", "display_name": "Linen shirt", "category": "tops", "attributes": ["blue"]},
        {"item_id": "red-skirt", "display_name": "Red skirt", "category": "skirts", "attributes": ["red"]},
        {"item_id": "navy-trousers", "display_name": "Navy trousers", "category": "trousers", "attributes": ["navy"]},
    ]
    allowed, excluded_count, excluded_ids = main._filter_npl_blocked_wardrobe_items(
        request_id="pnelly-npl-001",
        user_id="signed-user-42",
        wardrobe_items=items,
    )
    assert [item["item_id"] for item in allowed] == ["navy-trousers"]
    assert excluded_count == 2
    assert excluded_ids == ["shirt-001", "red-skirt"]


def test_pnelly_fails_closed_when_persistent_npl_is_not_configured(monkeypatch):
    monkeypatch.setenv("CIRVANNA_API_TOKEN", GATEWAY_TOKEN)
    monkeypatch.delenv("NPL_SERVICE_URL", raising=False)
    monkeypatch.delenv("NPL_SERVICE_TOKEN", raising=False)
    monkeypatch.delenv("NPL_EVIDENCE_HMAC_SECRET", raising=False)
    monkeypatch.setattr(main, "_resolve_verified_subject", lambda _header: "signed-user-42")
    monkeypatch.setattr(main, "_load_verified_usi_profile", lambda *_args, **_kwargs: SimpleNamespace(preferences=[]))
    client = TestClient(main.app)
    response = client.post(
        "/v1/pnelly/daily-looks",
        headers={"Authorization": f"Bearer {GATEWAY_TOKEN}", "X-End-User-Authorization": END_USER},
        json=request_body(),
    )
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "PNELLY_NPL_PROVIDER_NOT_CONFIGURED"


def test_pnelly_eepl_review_fails_closed_before_profile_or_look_composition(monkeypatch):
    monkeypatch.setenv("CIRVANNA_API_TOKEN", GATEWAY_TOKEN)
    monkeypatch.setattr(main, "_resolve_verified_subject", lambda _header: "signed-user-42")
    observed = {"profile": False, "compose": False}
    monkeypatch.setattr(main, "_load_verified_usi_profile", lambda *_args, **_kwargs: observed.__setitem__("profile", True))
    monkeypatch.setattr(main, "_pnelly_daily_looks", lambda *_args, **_kwargs: observed.__setitem__("compose", True))
    body = request_body()
    body["context"] = {}
    response = TestClient(main.app).post(
        "/v1/pnelly/daily-looks",
        headers={"Authorization": f"Bearer {GATEWAY_TOKEN}", "X-End-User-Authorization": END_USER},
        json=body,
    )
    assert response.status_code == 200, response.text
    assert response.json()["eligibility"]["verdict"] == "REVIEW"
    assert "EEPL_REQUIRED_CONTEXT_MISSING_LOCATION" in response.json()["eligibility"]["reason_codes"]
    assert response.json()["recommendation"] == {"look_count": 0, "ready_count": 0, "looks": []}
    assert response.json()["eligibility"]["cal_authorized"] is False
    assert observed == {"profile": False, "compose": False}


def test_pnelly_eepl_block_suppresses_daily_looks_for_disallowed_climate(monkeypatch):
    monkeypatch.setenv("CIRVANNA_API_TOKEN", GATEWAY_TOKEN)
    monkeypatch.setenv("EEPL_POLICY_REGISTRY_JSON", json.dumps({
        "adult-market": {
            "policy_version": "adult-v4", "minimum_age": None, "maximum_age": None,
            "allowed_locations": ["Nairobi", "Nairobi, Kenya"],
            "allowed_occasions": ["work", "everyday"],
            "allowed_climates": ["hot_humid"],
            "required_context": ["location", "occasion", "climate"],
        }
    }))
    monkeypatch.setattr(main, "_resolve_verified_subject", lambda _header: "signed-user-42")
    monkeypatch.setattr(main, "_load_verified_usi_profile", lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("profile must not load")))
    body = request_body()
    response = TestClient(main.app).post(
        "/v1/pnelly/daily-looks",
        headers={"Authorization": f"Bearer {GATEWAY_TOKEN}", "X-End-User-Authorization": END_USER},
        json=body,
    )
    assert response.status_code == 200, response.text
    assert response.json()["eligibility"]["verdict"] == "BLOCK"
    assert "EEPL_CLIMATE_NOT_ALLOWED" in response.json()["eligibility"]["reason_codes"]
    assert response.json()["recommendation"]["looks"] == []


def test_pnelly_eepl_drops_stale_context_and_routes_to_review(monkeypatch):
    monkeypatch.setenv("CIRVANNA_API_TOKEN", GATEWAY_TOKEN)
    monkeypatch.setattr(main, "_resolve_verified_subject", lambda _header: "signed-user-42")
    body = request_body()
    old = datetime.now(timezone.utc) - timedelta(days=8)
    body["context"]["location_observed_at"] = (datetime.now(timezone.utc) - timedelta(hours=48)).isoformat()
    body["context"]["occasion_observed_at"] = old.isoformat()
    body["context"]["climate_observed_at"] = (datetime.now(timezone.utc) - timedelta(hours=8)).isoformat()
    response = TestClient(main.app).post(
        "/v1/pnelly/daily-looks",
        headers={"Authorization": f"Bearer {GATEWAY_TOKEN}", "X-End-User-Authorization": END_USER},
        json=body,
    )
    assert response.status_code == 200, response.text
    evidence = response.json()["eligibility"]["context_evidence"]
    assert evidence["location"]["status"] == "stale_or_future"
    assert evidence["occasion"]["status"] == "stale_or_future"
    assert evidence["climate"]["status"] == "stale_or_future"
    assert response.json()["eligibility"]["verdict"] == "REVIEW"


def test_legacy_tari_gateway_route_is_hidden_compatibility_alias(monkeypatch):
    # The canonical handler is registered at both paths during one migration window.
    assert "/v1/pnelly/daily-looks" in main.app.openapi()["paths"]
    assert "/v1/tari/daily-looks" not in main.app.openapi()["paths"]



def test_pnelly_evaluation_trace_inventory_and_npl_blocks_are_gateway_populated(monkeypatch):
    monkeypatch.setenv("CIRVANNA_API_TOKEN", GATEWAY_TOKEN)
    monkeypatch.setenv("PNELLY_EVALUATION_TRACE_ENABLED", "true")
    monkeypatch.setenv("PNELLY_EVALUATION_TRACE_HMAC_SECRET", "trace-secret-with-at-least-thirty-two-bytes")
    monkeypatch.setattr(main, "_resolve_verified_subject", lambda _header: "signed-user-42")
    monkeypatch.setattr(main, "_load_verified_usi_profile", lambda *_args, **_kwargs: SimpleNamespace(preferences=[]))
    monkeypatch.setattr(main, "_pnelly_npl_provider_configured", lambda: True)
    monkeypatch.setattr(main, "_has_active_pnelly_evaluation_consent", lambda **_kwargs: True)
    captured = {}
    def filter_items(*, request_id, user_id, wardrobe_items):
        captured["filter_input"] = wardrobe_items
        return wardrobe_items[1:], 1, [wardrobe_items[0]["item_id"]]
    def compose(payload, style_signals, feedback_signals):
        captured["payload"] = payload
        return {"request_id": payload.request_id, "recommendation": {"evaluation_trace": {"trace_version": "1.0"}}}
    monkeypatch.setattr(main, "_filter_npl_blocked_wardrobe_items", filter_items)
    monkeypatch.setattr(main, "_load_consent_aware_wardrobe_likes", lambda _subject: {})
    monkeypatch.setattr(main, "_pnelly_daily_looks", compose)
    body = request_body()
    body["evaluation_consent_receipt_id"] = "active-style"
    body["evaluation_wardrobe_items"] = [{
        "item_id": "attacker-item", "owner_user_id": "signed-user-42",
        "display_name": "attacker", "category": "tops", "attributes": [], "status": "active",
    }]
    body["hard_excluded_item_ids"] = ["attacker-item"]
    response = TestClient(main.app).post(
        "/v1/pnelly/daily-looks",
        headers={"Authorization": f"Bearer {GATEWAY_TOKEN}", "X-End-User-Authorization": END_USER},
        json=body,
    )
    assert response.status_code == 200, response.text
    safe = captured["payload"]
    assert [item["item_id"] for item in safe.wardrobe_items] == [
        item["item_id"] for item in body["wardrobe_items"][1:]
    ]
    assert [item["item_id"] for item in safe.evaluation_wardrobe_items] == [
        item["item_id"] for item in body["wardrobe_items"]
    ]
    assert safe.hard_excluded_item_ids == [body["wardrobe_items"][0]["item_id"]]
    assert "attacker-item" not in [item["item_id"] for item in safe.evaluation_wardrobe_items]


def test_pnelly_evaluation_trace_fails_closed_without_hmac_secret(monkeypatch):
    monkeypatch.setenv("CIRVANNA_API_TOKEN", GATEWAY_TOKEN)
    monkeypatch.setenv("PNELLY_EVALUATION_TRACE_ENABLED", "true")
    monkeypatch.delenv("PNELLY_EVALUATION_TRACE_HMAC_SECRET", raising=False)
    monkeypatch.setattr(main, "_resolve_verified_subject", lambda _header: "signed-user-42")
    monkeypatch.setattr(main, "_load_verified_usi_profile", lambda *_args, **_kwargs: SimpleNamespace(preferences=[]))
    monkeypatch.setattr(main, "_pnelly_npl_provider_configured", lambda: True)
    client = TestClient(main.app)
    response = client.post(
        "/v1/pnelly/daily-looks",
        headers={"Authorization": f"Bearer {GATEWAY_TOKEN}", "X-End-User-Authorization": END_USER},
        json=request_body(),
    )
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "PNELLY_EVALUATION_TRACE_SIGNING_NOT_CONFIGURED"


def test_identity_consent_helper_accepts_only_active_style_learning_receipts(monkeypatch):
    monkeypatch.setenv("IDENTITY_SERVICE_URL", "https://identity.example")
    monkeypatch.setenv("IDENTITY_SERVICE_TOKEN", "identity-service-test-token-with-more-than-32-bytes")
    class FakeResponse:
        status_code = 200
        def json(self):
            return [
                {"receipt_id": "active-style", "scope": "style_learning", "granted": True, "revoked_at": None},
                {"receipt_id": "revoked-style", "scope": "style_learning", "granted": True, "revoked_at": "2026-11-01T00:00:00Z"},
                {"receipt_id": "wrong-scope", "scope": "analytics", "granted": True, "revoked_at": None},
            ]
    class FakeClient:
        def __init__(self, **_kwargs):
            self.requested_url = None
        def __enter__(self):
            return self
        def __exit__(self, *_args):
            return False
        def get(self, url, headers):
            self.requested_url = url
            assert headers["Authorization"].startswith("Bearer ")
            return FakeResponse()
    monkeypatch.setattr(main.httpx, "Client", FakeClient)
    assert main._has_active_pnelly_evaluation_consent(user_id="signed-user-42", receipt_id="active-style") is True
    assert main._has_active_pnelly_evaluation_consent(user_id="signed-user-42", receipt_id="revoked-style") is False
    assert main._has_active_pnelly_evaluation_consent(user_id="signed-user-42", receipt_id="wrong-scope") is False
    assert main._has_active_pnelly_evaluation_consent(user_id="signed-user-42", receipt_id=None) is False



def test_pnelly_evaluation_trace_requires_active_user_consent(monkeypatch):
    monkeypatch.setenv("CIRVANNA_API_TOKEN", GATEWAY_TOKEN)
    monkeypatch.setenv("NPL_SERVICE_URL", "https://npl.example.test")
    monkeypatch.setenv("NPL_SERVICE_TOKEN", "npl-internal-token-more-than-thirty-two-bytes")
    monkeypatch.setenv("NPL_EVIDENCE_HMAC_SECRET", "npl-evidence-secret-more-than-thirty-two-bytes")
    monkeypatch.setenv("PNELLY_EVALUATION_TRACE_ENABLED", "true")
    monkeypatch.setenv("PNELLY_EVALUATION_TRACE_HMAC_SECRET", "trace-secret-with-at-least-thirty-two-bytes")
    monkeypatch.setattr(main, "_resolve_verified_subject", lambda _header: "signed-user-42")
    monkeypatch.setattr(main, "_load_verified_usi_profile", lambda *_args, **_kwargs: SimpleNamespace(preferences=[]))
    monkeypatch.setattr(main, "_pnelly_npl_provider_configured", lambda: True)
    monkeypatch.setattr(main, "_has_active_pnelly_evaluation_consent", lambda **_kwargs: False)
    response = TestClient(main.app).post(
        "/v1/pnelly/daily-looks",
        headers={"Authorization": f"Bearer {GATEWAY_TOKEN}", "X-End-User-Authorization": END_USER},
        json=request_body(),
    )
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "PNELLY_EVALUATION_CONSENT_REQUIRED"



def test_pnelly_gateway_rejects_malformed_rotation_request_state(monkeypatch):
    monkeypatch.setenv("CIRVANNA_API_TOKEN", GATEWAY_TOKEN)
    monkeypatch.setattr(main, "_resolve_verified_subject", lambda _header: "signed-user-42")
    headers = {
        "Authorization": f"Bearer {GATEWAY_TOKEN}",
        "X-End-User-Authorization": END_USER,
    }
    body = request_body()
    body["rotation_cycle_started_at"] = "not-a-date!"
    response = TestClient(main.app).post(
        "/v1/pnelly/daily-looks", headers=headers, json=body,
    )
    assert response.status_code == 422

    body = request_body()
    body["rotation_seen_item_ids"] = ["shirt-001", "shirt-001"]
    response = TestClient(main.app).post(
        "/v1/pnelly/daily-looks", headers=headers, json=body,
    )
    assert response.status_code == 422


def test_pnelly_theme_education_remains_available_when_eepl_requires_review(monkeypatch):
    monkeypatch.setenv("CIRVANNA_API_TOKEN", GATEWAY_TOKEN)
    monkeypatch.setattr(main, "_resolve_verified_subject", lambda _header: "signed-user-42")
    monkeypatch.setattr(
        main,
        "evaluate_eepl",
        lambda *args, **kwargs: SimpleNamespace(
            verdict=SimpleNamespace(value="review"),
            policy_id="context-policy",
            policy_version="1.0",
            candidate_id="pnelly-daily-001",
            reason_codes=("CLIMATE_CONTEXT_MISSING",),
            explanations=("Declare the climate before outfit composition.",),
        ),
    )
    seen = {}

    def theme_only_guide(occasion):
        seen["occasion"] = occasion
        return {"status": "recognized", "label": "Old Money"}

    monkeypatch.setattr(main, "_pnelly_occasion_guide", theme_only_guide)
    body = request_body()
    body["occasion"] = "old money themed party"
    client = TestClient(main.app)
    response = client.post(
        "/v1/pnelly/daily-looks",
        headers={"Authorization": f"Bearer {GATEWAY_TOKEN}", "X-End-User-Authorization": END_USER},
        json=body,
    )
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["eligibility"]["verdict"] == "REVIEW"
    assert result["recommendation"]["look_count"] == 0
    assert result["recommendation"]["looks"] == []
    assert result["recommendation"]["theme_guide"]["label"] == "Old Money"
    assert seen == {"occasion": "old money themed party"}


def test_pnelly_daily_looks_ignores_client_age_and_reviews_age_dependent_policy(monkeypatch):
    monkeypatch.setenv("CIRVANNA_API_TOKEN", GATEWAY_TOKEN)
    policy_registry = json.loads(os.getenv("EEPL_POLICY_REGISTRY_JSON", "{}"))
    policy_registry["adult-market"]["minimum_age"] = 18
    monkeypatch.setenv("EEPL_POLICY_REGISTRY_JSON", json.dumps(policy_registry))
    monkeypatch.setattr(main, "_resolve_verified_subject", lambda _header: "signed-user-42")
    observed = {"profile": False, "compose": False}
    monkeypatch.setattr(
        main, "_load_verified_usi_profile",
        lambda *_args, **_kwargs: observed.__setitem__("profile", True),
    )
    monkeypatch.setattr(
        main, "_pnelly_daily_looks",
        lambda *_args, **_kwargs: observed.__setitem__("compose", True),
    )
    body = request_body()
    body["context"]["age_years"] = 17
    response = TestClient(main.app).post(
        "/v1/pnelly/daily-looks",
        headers={"Authorization": f"Bearer {GATEWAY_TOKEN}", "X-End-User-Authorization": END_USER},
        json=body,
    )
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["eligibility"]["verdict"] == "REVIEW"
    assert "EEPL_REQUIRED_CONTEXT_MISSING_AGE" in result["eligibility"]["reason_codes"]
    assert result["eligibility"]["context_evidence"]["age"]["status"] == "unverified_client_value"
    assert result["recommendation"] == {"look_count": 0, "ready_count": 0, "looks": []}
    assert observed == {"profile": False, "compose": False}
