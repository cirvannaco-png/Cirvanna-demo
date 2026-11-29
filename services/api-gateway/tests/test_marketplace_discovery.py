from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app import main

TOKEN = "gateway-discovery-test-token-with-32-bytes"
P1 = "2e4c0b5a-d9b4-4b96-87f0-5c92f120d14f"
P2 = "3e4c0b5a-d9b4-4b96-87f0-5c92f120d14f"


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("CIRVANNA_API_TOKEN", TOKEN)
    monkeypatch.setenv("COMMERCE_MARKETPLACE_READ_TOKEN", "gateway-commerce-read-test-token-with-32-bytes")
    monkeypatch.setenv("CIRVANNA_AUDIT_DB", str(tmp_path / "audit.sqlite3"))
    monkeypatch.setenv("CIRVANNA_REQUIRE_VERIFIED_IDENTITY", "true")
    return TestClient(main.app)


def payload():
    return {
        "user_id": "subject-verified-1",
        "query": "cotton shirt",
        "category": "shirt",
        "currency": "KES",
        "limit": 10,
        "context": {"age_years": 25, "location": "Nairobi", "occasion": "everyday", "climate": "warm"},
    }


def auth():
    return {
        "Authorization": f"Bearer {TOKEN}",
        "X-End-User-Authorization": "Bearer verified-user-token",
    }


def product(pid, name, attrs):
    return {
        "product_id": pid, "sku": "SKU-" + pid[:4], "name": name, "category": "shirt",
        "brand": "Cirvanna", "price_minor": 10000, "currency": "KES",
        "attributes": attrs, "image_urls": ["https://cdn.example.test/unverified-person-photo.jpg"], "status": "active", "catalog_version": 1,
    }


def offer(pid, variant, price):
    return {
        "catalog_product_id": pid, "variant_id": variant, "listing_id": "listing-" + variant,
        "merchant_id": "merchant-1", "merchant_name": "Merchant", "product_name": "Shirt",
        "category": "shirt", "image_urls": ["https://cdn.example.test/unverified-offer-photo.jpg"], "product": {"image_urls": ["https://cdn.example.test/nested-photo.jpg"]}, "sku": "SKU-" + variant,
        "options": {"size": "M"}, "price_minor": price, "currency": "KES", "available_stock": 4,
    }


def test_discovery_returns_only_products_authorized_by_cal(client, monkeypatch):
    from usi import StylePreference, USIProfile
    products = [product(P1, "Minimal shirt", {"style": "minimal", "material": "cotton"}), product(P2, "Classic shirt", {"style": "classic", "material": "cotton"})]
    offers = [offer(P1, "v1", 10000), offer(P2, "v2", 9000)]
    profile = USIProfile(
        profile_id="profile-1", user_id="subject-verified-1", version="2",
        preferences=(StylePreference(preference_id="p1", user_id="subject-verified-1", attribute="minimal"),),
    )
    monkeypatch.setattr(main, "_resolve_verified_subject", lambda _token: "subject-verified-1")
    monkeypatch.setattr(main, "_load_verified_usi_profile", lambda _subject, **_kwargs: profile)
    monkeypatch.setattr(main, "_discover_catalog_and_offers", lambda _payload: (products, offers))
    show = main.CandidateDecisionOutput(
        product_id=P1, sku="SKU-1", name="Minimal shirt", category="shirt", brand="Cirvanna",
        price_minor=10000, currency="KES", image_urls=[], catalog_version=1, verdict="show",
        may_display=True, reasons=[], policy_version="policy-1", arbitration_contract_version="1",
        decision_pipeline_contract_version="1",
    )
    review = main.CandidateDecisionOutput(
        product_id=P2, sku="SKU-2", name="Classic shirt", category="shirt", brand="Cirvanna",
        price_minor=9000, currency="KES", image_urls=[], catalog_version=1, verdict="review",
        may_display=False, reasons=[], policy_version="policy-1", arbitration_contract_version="1",
        decision_pipeline_contract_version="1",
    )
    monkeypatch.setattr(main, "evaluate_decisions", lambda *_args: main.DecisionResponse(
        schema_version="1.0", request_id="req-1", created_at="2026-11-02T00:00:00Z", candidates=[show, review]
    ))
    response = client.post("/v1/discover", headers=auth(), json=payload())
    assert response.status_code == 200, response.text
    assert "no-store" in response.headers["cache-control"].casefold()
    assert response.headers["pragma"] == "no-cache"
    assert response.headers["expires"] == "0"
    data = response.json()
    assert [item["product"]["product_id"] for item in data["displayable_products"]] == [P1]
    assert data["displayable_products"][0]["product"]["image_urls"] == []
    assert data["displayable_products"][0]["offer"]["image_urls"] == []
    assert data["displayable_products"][0]["offer"]["product"]["image_urls"] == []
    assert data["withheld_candidate_ids"][0]["product_id"] == P2
    assert "product" not in data["withheld_candidate_ids"][0]
    assert data["display_authority"] == "CaTaCaCi/CAL"
    assert data["displayable_products"][0]["merchant_comparison"]["status"] == "unavailable"
    assert data["displayable_products"][0]["merchant_comparison"]["landed_cost_available"] is False


def test_discovery_fails_closed_when_verified_identity_is_disabled(client, monkeypatch):
    monkeypatch.setenv("CIRVANNA_REQUIRE_VERIFIED_IDENTITY", "false")
    response = client.post("/v1/discover", headers=auth(), json=payload())
    assert response.status_code == 503
    assert "no-store" in response.headers["cache-control"].casefold()
    assert response.json()["detail"]["code"] == "VERIFIED_IDENTITY_REQUIRED_FOR_DISCOVERY"


def test_rank_score_is_weighted_explicit_match_not_probability():
    from usi import StylePreference, USIProfile
    profile = USIProfile(
        profile_id="profile-1", user_id="subject-1", version="1",
        preferences=(
            StylePreference(preference_id="a", user_id="subject-1", attribute="minimal", weight=0.75),
            StylePreference(preference_id="b", user_id="subject-1", attribute="linen", weight=0.25),
        ),
    )
    score = main._style_rank_score(product(P1, "Minimal linen", {"style": "minimal"}), profile)
    assert score == pytest.approx(0.75)


def test_wardrobe_match_uses_only_exact_declared_item_attributes():
    item = {
        "item_id": "closet-1",
        "category": "tops",
        "attributes": ["blue", "cotton", "minimal"],
    }
    candidate = product(P1, "Blue linen shirt", {"color": "blue", "material": "linen", "style": "minimal"})
    result = main._wardrobe_match(candidate, [item])
    assert result["owned_item_ids"] == ["closet-1"]
    assert result["matched_attributes"] == ["blue", "minimal"]
    assert result["score"] == pytest.approx(0.10)


def test_eepl_context_handoff_rejects_missing_or_stale_provenance():
    from datetime import datetime, timedelta, timezone
    now = datetime.now(timezone.utc)
    stale = (now - timedelta(hours=8)).isoformat()
    context = main.ContextInput(
        location="Subukia",
        occasion="everyday",
        climate="warm",
        location_source="user_declared",
        location_observed_at=now.isoformat(),
        occasion_source="user_declared",
        occasion_observed_at=now.isoformat(),
        climate_source="weather_provider",
        climate_observed_at=stale,
    )
    normalized, evidence = main._fresh_context_for_eepl(context, strict=True)
    assert normalized.location == "Subukia"
    assert normalized.occasion == "everyday"
    assert normalized.climate is None
    assert evidence["location"]["status"] == "current"
    assert evidence["occasion"]["status"] == "current"
    assert evidence["climate"]["status"] == "stale_or_future"


def test_eepl_wardrobe_context_requires_explicit_timestamp_and_source():
    context = main.ContextInput(location="Nairobi", occasion="formal", climate="warm")
    normalized, evidence = main._fresh_context_for_eepl(context, strict=True)
    assert normalized.location is None
    assert normalized.occasion is None
    assert normalized.climate is None
    assert all(evidence[field]["status"] == "missing_value_or_provenance" for field in ("location", "occasion", "climate"))
    # Age is not ordinary discovery context; verified age evidence is a separate signed attestation.
    assert normalized.age_years is None
    assert evidence["age"]["status"] == "missing"


def test_discovery_uses_verified_wardrobe_and_suppresses_owned_catalog_product(client, monkeypatch):
    from usi import USIProfile, StylePreference
    monkeypatch.setenv("NPL_SERVICE_URL", "https://npl.example.test")
    monkeypatch.setenv("NPL_SERVICE_TOKEN", "npl-internal-token-more-than-thirty-two-bytes")
    monkeypatch.setenv("NPL_EVIDENCE_HMAC_SECRET", "npl-evidence-secret-more-than-thirty-two-bytes")
    products = [
        product(P1, "Blue linen shirt", {"color": "blue", "material": "linen", "style": "minimal"}),
        product(P2, "Classic cotton shirt", {"color": "white", "material": "cotton", "style": "classic"}),
    ]
    offers = [offer(P1, "v1", 10000), offer(P2, "v2", 9000)]
    profile = USIProfile(
        profile_id="profile-1", user_id="subject-verified-1", version="2",
        preferences=(StylePreference(preference_id="p1", user_id="subject-verified-1", attribute="minimal"),),
    )
    monkeypatch.setattr(main, "_resolve_verified_subject", lambda _token: "subject-verified-1")
    monkeypatch.setattr(main, "_load_verified_usi_profile", lambda _subject, **_kwargs: profile)
    monkeypatch.setattr(main, "_load_verified_wardrobe", lambda _subject: [{
        "owner_user_id": "subject-verified-1",
        "item_id": "closet-1",
        "category": "tops",
        "attributes": ["blue", "minimal"],
        "catalog_product_id": P1,
        "status": "active",
    }])
    monkeypatch.setattr(main, "_load_consent_aware_wardrobe_likes", lambda _subject: {})
    monkeypatch.setattr(main, "_discover_catalog_and_offers", lambda _payload: (products, offers))
    captured = {}
    show = main.CandidateDecisionOutput(
        product_id=P2, sku="SKU-2", name="Classic cotton shirt", category="shirt", brand="Cirvanna",
        price_minor=9000, currency="KES", image_urls=[], catalog_version=1, verdict="show",
        may_display=True, reasons=[], policy_version="policy-1", arbitration_contract_version="1",
        decision_pipeline_contract_version="1",
    )
    def decisions(request, _authorization):
        captured["context"] = request.context
        return main.DecisionResponse(schema_version="1.0", request_id="req-wardrobe", created_at="2026-11-05T00:00:00Z", candidates=[show])
    monkeypatch.setattr(main, "evaluate_decisions", decisions)
    observed_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    request = {
        **payload(),
        "use_wardrobe_context": True,
        "context": {
            "age_years": 25,
            "location": "Subukia",
            "location_source": "user_declared",
            "location_observed_at": observed_at,
            "occasion": "everyday",
            "occasion_source": "user_declared",
            "occasion_observed_at": observed_at,
            "climate": "warm",
            "climate_source": "user_declared",
            "climate_observed_at": observed_at,
        },
    }
    response = client.post("/v1/discover", headers=auth(), json=request)
    assert response.status_code == 200, response.text
    data = response.json()
    assert [x["product"]["product_id"] for x in data["displayable_products"]] == [P2]
    assert data["withheld_candidate_ids"][0]["reason_code"] == "ALREADY_IN_WARDROBE"
    assert data["displayable_products"][0]["wardrobe_compatibility"]["matched_owned_item_ids"] == []
    assert captured["context"].location == "Subukia"
    assert data["wardrobe_context"]["active_item_count"] == 1


def test_wardrobe_discovery_fails_closed_without_npl_configuration(client, monkeypatch):
    monkeypatch.delenv("NPL_SERVICE_URL", raising=False)
    monkeypatch.delenv("NPL_SERVICE_TOKEN", raising=False)
    monkeypatch.delenv("NPL_EVIDENCE_HMAC_SECRET", raising=False)
    monkeypatch.setattr(main, "_resolve_verified_subject", lambda _token: "subject-verified-1")
    monkeypatch.setattr(main, "_load_verified_usi_profile", lambda _subject, **_kwargs: object())
    response = client.post("/v1/discover", headers=auth(), json={**payload(), "use_wardrobe_context": True})
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "NPL_PROVIDER_REQUIRED_FOR_WARDROBE_DISCOVERY"


def test_wardrobe_match_adds_bounded_consent_feedback_bonus():
    product = {
        "category": "shirt",
        "attributes": {"color": "blue", "material": "cotton", "style": "minimal"},
    }
    wardrobe = [{
        "item_id": "owned-1",
        "category": "tops",
        "attributes": ["blue", "cotton"],
    }]
    no_feedback = main._wardrobe_match(product, wardrobe, {})
    positive = main._wardrobe_match(product, wardrobe, {"minimal": 0.15, "blue": 0.15})
    assert positive["score"] > no_feedback["score"]
    assert positive["consented_positive_feedback_score"] == 0.15
    assert positive["positive_feedback_attributes"] == ["blue", "minimal"]
    assert positive["score"] <= 0.40


def test_wardrobe_positive_tal_features_ignore_revoked_consent_and_nonpositive_events(monkeypatch):
    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone.utc)
    class FakeResponse:
        status_code = 200
        def json(self):
            return {
                "subject_id": "subject-1",
                "consent_receipts": [
                    {"receipt_id": "revoked", "scope": "style_learning", "granted": True, "revoked_at": now.isoformat()},
                    {"receipt_id": "active", "scope": "style_learning", "granted": True, "revoked_at": None},
                ],
                "events": [
                    {"event_id":"like-1","event_kind":"observation","feature_key":"wardrobe.feedback.like","consent_receipt_id":"revoked","observed_at":now.isoformat(),"expires_at":(now+timedelta(days=1)).isoformat(),"value":'{"attributes":["blue"]}'},
                    {"event_id":"like-2","event_kind":"observation","feature_key":"wardrobe.feedback.like","consent_receipt_id":"active","observed_at":now.isoformat(),"expires_at":(now+timedelta(days=1)).isoformat(),"value":'{"attributes":["linen","blue"]}'},
                    {"event_id":"dislike-1","event_kind":"observation","feature_key":"wardrobe.feedback.dislike","consent_receipt_id":"active","observed_at":now.isoformat(),"expires_at":(now+timedelta(days=1)).isoformat(),"value":'{"attributes":["leather"]}'},
                    {"event_id":"expired","event_kind":"observation","feature_key":"wardrobe.feedback.wear","consent_receipt_id":"active","observed_at":now.isoformat(),"expires_at":(now-timedelta(days=1)).isoformat(),"value":'{"attributes":["wool"]}'},
                ],
            }
    class FakeClient:
        def __init__(self, **kwargs): pass
        def __enter__(self): return self
        def __exit__(self,*args): return False
        def get(self,*args,**kwargs): return FakeResponse()
    monkeypatch.setenv("IDENTITY_SERVICE_URL","https://identity.example.test")
    monkeypatch.setenv("IDENTITY_SERVICE_TOKEN","identity-internal-token-more-than-thirty-two-bytes")
    monkeypatch.setattr(main.httpx,"Client",FakeClient)
    result=main._load_consent_aware_wardrobe_likes("subject-1")
    assert result == {"blue":0.03,"linen":0.03}


def test_wardrobe_learning_without_identity_provider_has_no_personalization_bonus(monkeypatch):
    monkeypatch.delenv("IDENTITY_SERVICE_URL", raising=False)
    monkeypatch.delenv("IDENTITY_SERVICE_TOKEN", raising=False)
    assert main._load_consent_aware_wardrobe_likes("subject-1") == {}


def test_wardrobe_discovery_can_use_closet_without_identity_profile_provider(monkeypatch):
    monkeypatch.delenv("IDENTITY_SERVICE_URL", raising=False)
    monkeypatch.delenv("IDENTITY_SERVICE_TOKEN", raising=False)
    profile = main._load_verified_usi_profile("verified-subject-1", allow_without_consent=True)
    assert profile.user_id == "verified-subject-1"
    assert profile.preferences == ()
    assert profile.version == "profile-storage-provider-not-configured"


def test_standard_discovery_still_requires_usi_profile_provider(monkeypatch):
    monkeypatch.delenv("IDENTITY_SERVICE_URL", raising=False)
    monkeypatch.delenv("IDENTITY_SERVICE_TOKEN", raising=False)
    with pytest.raises(main.HTTPException) as error:
        main._load_verified_usi_profile("verified-subject-1")
    assert error.value.status_code == 503


def test_eepl_context_handoff_exercises_block_review_and_pass_verdicts():
    from eepl import ContextField, EEPLContext, EEPLPolicy, GateVerdict, evaluate

    policy = EEPLPolicy(
        policy_id="wardrobe-recommendation-context",
        minimum_age=18,
        allowed_locations=("Nakuru", "Nairobi"),
        allowed_occasions=("everyday", "formal"),
        allowed_climates=("warm", "cool"),
        required_context=(ContextField.LOCATION, ContextField.OCCASION, ContextField.CLIMATE),
    )

    blocked = evaluate(
        policy,
        EEPLContext(
            user_id="subject-1", age_years=25, location="Nakuru",
            occasion="everyday", climate="cold",
        ),
        "candidate-blocked",
    )
    assert blocked.verdict is GateVerdict.BLOCK
    assert "EEPL_CLIMATE_NOT_ALLOWED" in blocked.reason_codes

    review = evaluate(
        policy,
        EEPLContext(
            user_id="subject-1", age_years=25, location="Nakuru",
            occasion=None, climate="warm",
        ),
        "candidate-review",
    )
    assert review.verdict is GateVerdict.REVIEW
    assert "EEPL_REQUIRED_CONTEXT_MISSING_OCCASION" in review.reason_codes

    passed = evaluate(
        policy,
        EEPLContext(
            user_id="subject-1", age_years=25, location="Nakuru",
            occasion="everyday", climate="warm",
        ),
        "candidate-pass",
    )
    assert passed.verdict is GateVerdict.PASS
    assert passed.reason_codes == ("EEPL_POLICY_PASSED",)


def test_stale_wardrobe_context_is_downgraded_to_eepl_review_not_inferred():
    from datetime import datetime, timedelta, timezone
    from eepl import ContextField, EEPLContext, EEPLPolicy, GateVerdict, evaluate

    now = datetime.now(timezone.utc)
    stale_context = main.ContextInput(
        location="Nakuru",
        occasion="everyday",
        climate="warm",
        location_source="user_declared",
        location_observed_at=(now - timedelta(days=3)).isoformat(),
        occasion_source="user_declared",
        occasion_observed_at=now.isoformat(),
        climate_source="user_declared",
        climate_observed_at=now.isoformat(),
    )
    normalized, evidence = main._fresh_context_for_eepl(stale_context, strict=True)
    assert normalized.location is None
    assert evidence["location"]["status"] == "stale_or_future"

    result = evaluate(
        EEPLPolicy(
            policy_id="wardrobe-context-required",
            allowed_locations=("Nakuru",),
            required_context=(ContextField.LOCATION,),
        ),
        EEPLContext(
            user_id="subject-1",
            location=normalized.location,
            occasion=normalized.occasion,
            climate=normalized.climate,
        ),
        "candidate-review",
    )
    assert result.verdict is GateVerdict.REVIEW
    assert "EEPL_REQUIRED_CONTEXT_MISSING_LOCATION" in result.reason_codes

def test_discovery_requires_dedicated_commerce_offer_read_token(monkeypatch):
    monkeypatch.setenv("CATALOG_SERVICE_URL", "https://catalog.example.test")
    monkeypatch.setenv("CATALOG_API_TOKEN", "catalog-internal-token-more-than-thirty-two-bytes")
    monkeypatch.setenv("COMMERCE_API_URL", "https://commerce.example.test")
    monkeypatch.delenv("COMMERCE_MARKETPLACE_READ_TOKEN", raising=False)
    request = main.DiscoveryRequest(
        user_id="subject-verified-1", query="", category="shirt",
        market_country_code="KE", offset=0, limit=10,
    )
    with pytest.raises(main.HTTPException) as error:
        main._discover_catalog_and_offers(request)
    assert error.value.status_code == 503
    assert error.value.detail["code"] == "COMMERCE_OFFERS_NOT_CONFIGURED"


def test_discovery_forwards_market_destination_and_fulfilment_filters_to_commerce(monkeypatch):
    monkeypatch.setenv("CATALOG_SERVICE_URL", "https://catalog.example.test")
    monkeypatch.setenv("CATALOG_API_TOKEN", "catalog-internal-token-more-than-thirty-two-bytes")
    monkeypatch.setenv("COMMERCE_API_URL", "https://commerce.example.test")
    commerce_read_token = "gateway-commerce-read-test-token-with-32-bytes"
    monkeypatch.setenv("COMMERCE_MARKETPLACE_READ_TOKEN", commerce_read_token)
    calls = []

    class FakeResponse:
        status_code = 200

        def __init__(self, body):
            self._body = body

        def json(self):
            return self._body

    class FakeClient:
        def __init__(self, **_kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def get(self, url, **kwargs):
            calls.append((url, kwargs))
            if url.endswith("/products"):
                return FakeResponse({"items": [product(P1, "Minimal shirt", {"style": "minimal"})], "total": 1})
            return FakeResponse({"items": [offer(P1, "v1", 10000)], "total": 1})

    monkeypatch.setattr(main.httpx, "Client", FakeClient)
    request = main.DiscoveryRequest(
        user_id="subject-verified-1",
        query="",
        category="shirt",
        market_country_code="KE",
        display_currency="KES",
        destination_key="Nakuru/Subukia",
        fulfillment_mode="courier_delivery",
        radius_km=75,
        offset=20,
        limit=15,
    )

    products, offers = main._discover_catalog_and_offers(request)

    assert [item["product_id"] for item in products] == [P1]
    assert [item["catalog_product_id"] for item in offers] == [P1]
    assert calls[0][0] == "https://catalog.example.test/products"
    assert calls[0][1]["params"] == {"limit": 15, "offset": 20, "category": "shirt"}
    assert calls[1][0] == "https://commerce.example.test/marketplace/offers"
    assert calls[1][1]["headers"]["X-Commerce-Marketplace-Read-Token"] == commerce_read_token
    assert calls[1][1]["params"] == {
        "limit": 15,
        "offset": 20,
        "category": "shirt",
        "market_country_code": "KE",
        "display_currency": "KES",
        "destination_key": "Nakuru/Subukia",
        "radius_km": 75.0,
        "fulfillment_mode": "courier_delivery",
    }


def test_discovery_query_may_be_empty_for_market_browse():
    request = main.DiscoveryRequest(user_id="subject-verified-1", query="", market_country_code="KE")
    assert request.query == ""


def _decision(product_id: str, catalog_version: int = 1):
    return main.CandidateDecisionOutput(
        product_id=product_id, sku=None, name=None, category=None, brand=None,
        price_minor=None, currency=None, image_urls=[], catalog_version=catalog_version,
        verdict="review", may_display=False, reasons=[], policy_version="policy-1",
        arbitration_contract_version="1", decision_pipeline_contract_version="1",
    )


def _decision_response(*candidates, request_id="req-cal-1"):
    return main.DecisionResponse(
        schema_version="1.0", request_id=request_id,
        created_at="2026-11-22T00:00:00Z", candidates=list(candidates),
    )


def test_cal_discovery_response_must_cover_exact_candidate_set_and_versions():
    indexed = main._index_discovery_cal_decisions(
        _decision_response(_decision(P1, 1), _decision(P2, 2)),
        {P1: 1, P2: 2},
    )
    assert set(indexed) == {P1, P2}

    with pytest.raises(main.HTTPException) as duplicate:
        main._index_discovery_cal_decisions(
            _decision_response(_decision(P1, 1), _decision(P1, 1)), {P1: 1}
        )
    assert duplicate.value.detail["code"] == "CAL_DISCOVERY_DUPLICATE_CANDIDATE"

    with pytest.raises(main.HTTPException) as missing:
        main._index_discovery_cal_decisions(_decision_response(_decision(P1, 1)), {P1: 1, P2: 2})
    assert missing.value.detail["code"] == "CAL_DISCOVERY_CANDIDATE_SET_INCOMPLETE"

    with pytest.raises(main.HTTPException) as foreign:
        main._index_discovery_cal_decisions(
            _decision_response(_decision("foreign-product", 1)), {P1: 1}
        )
    assert foreign.value.detail["code"] == "CAL_DISCOVERY_FOREIGN_CANDIDATE"

    with pytest.raises(main.HTTPException) as stale:
        main._index_discovery_cal_decisions(_decision_response(_decision(P1, 2)), {P1: 1})
    assert stale.value.status_code == 409
    assert stale.value.detail["code"] == "CAL_DISCOVERY_CATALOG_VERSION_MISMATCH"


def test_cal_discovery_response_requires_a_nonempty_request_id():
    with pytest.raises(main.HTTPException) as invalid:
        main._index_discovery_cal_decisions(
            _decision_response(_decision(P1, 1), request_id=" "), {P1: 1}
        )
    assert invalid.value.detail["code"] == "CAL_DISCOVERY_RESPONSE_INVALID"


def test_eepl_does_not_treat_client_supplied_age_as_verified_evidence():
    context = main.ContextInput(
        age_years=17,
        location="Nairobi",
        occasion="everyday",
        climate="warm",
        location_source="user_declared",
        location_observed_at=datetime.now(timezone.utc).isoformat(),
        occasion_source="user_declared",
        occasion_observed_at=datetime.now(timezone.utc).isoformat(),
        climate_source="user_declared",
        climate_observed_at=datetime.now(timezone.utc).isoformat(),
    )
    normalized, evidence = main._fresh_context_for_eepl(context, strict=True)
    assert normalized.age_years is None
    assert evidence["age"]["status"] == "unverified_client_value"
    assert evidence["age"]["source"] is None
    assert evidence["age"]["observed_at"] is None


def test_saved_market_preference_is_used_only_when_one_active_market_is_selected():
    from usi import StylePreference, USIProfile

    profile = USIProfile(
        profile_id="profile-market", user_id="subject-1", version="4",
        preferences=(
            StylePreference(preference_id="market-ke", user_id="subject-1", attribute="market:KE", active=True),
            StylePreference(preference_id="style-classic", user_id="subject-1", attribute="style:classic", active=True),
        ),
    )
    assert main._profile_market_country_code(profile) == "KE"

    ambiguous = USIProfile(
        profile_id="profile-market-ambiguous", user_id="subject-1", version="5",
        preferences=(
            StylePreference(preference_id="market-ke", user_id="subject-1", attribute="market:KE", active=True),
            StylePreference(preference_id="market-ng", user_id="subject-1", attribute="market:NG", active=True),
        ),
    )
    assert main._profile_market_country_code(ambiguous) is None


def test_inactive_or_foreign_market_preferences_are_not_used():
    from usi import StylePreference, USIProfile

    from types import SimpleNamespace
    profile = SimpleNamespace(
        user_id="subject-1",
        preferences=(
            StylePreference(preference_id="market-ke", user_id="subject-1", attribute="market:KE", active=False),
            # A corrupted/foreign preference must be ignored even if a malformed
            # profile object reaches the resolver.
            StylePreference(preference_id="market-ng", user_id="another-user", attribute="market:NG", active=True),
        ),
    )
    assert main._profile_market_country_code(profile) is None


def test_cultural_identity_provider_is_required_only_when_opt_in_feature_is_enabled(monkeypatch):
    monkeypatch.setenv("CIRVANNA_ENVIRONMENT", "production")
    monkeypatch.setenv("CULTURAL_IDENTITY_ENFORCEMENT_REQUIRED", "true")
    monkeypatch.delenv("CULTURAL_IDENTITY_SERVICE_URL", raising=False)
    monkeypatch.delenv("CULTURAL_IDENTITY_SERVICE_TOKEN", raising=False)
    monkeypatch.delenv("CULTURAL_IDENTITY_HMAC_SECRET", raising=False)

    with pytest.raises(main.HTTPException) as error:
        main._load_persisted_cultural_requirements(
            request_id="request-123", user_id="subject-1", product_id=P1,
            attributes=("material:linen",), attributes_complete=True,
        )
    assert error.value.status_code == 503
    assert error.value.detail["code"] == "CULTURAL_IDENTITY_PROVIDER_REQUIRED"


def test_undeclared_shopper_in_production_has_no_cultural_restrictions_when_feature_is_not_enabled(monkeypatch):
    monkeypatch.setenv("CIRVANNA_ENVIRONMENT", "production")
    monkeypatch.setenv("CULTURAL_IDENTITY_ENFORCEMENT_REQUIRED", "false")
    monkeypatch.delenv("CULTURAL_IDENTITY_SERVICE_URL", raising=False)
    monkeypatch.delenv("CULTURAL_IDENTITY_SERVICE_TOKEN", raising=False)
    monkeypatch.delenv("CULTURAL_IDENTITY_HMAC_SECRET", raising=False)
    assert main._load_persisted_cultural_requirements(
        request_id="request-123", user_id="subject-1", product_id=P1,
        attributes=("material:linen",), attributes_complete=True,
    ) == ()


def test_marketplace_discovery_uses_saved_market_but_respects_explicit_override():
    from usi import StylePreference, USIProfile

    profile = USIProfile(
        profile_id="profile-market", user_id="subject-verified-1", version="8",
        preferences=(StylePreference(
            preference_id="market-ke", user_id="subject-verified-1",
            attribute="market:KE", active=True,
        ),),
    )
    request = main.DiscoveryRequest(user_id="subject-verified-1", query="linen")
    assert main._discovery_payload_with_profile_market(request, profile).market_country_code == "KE"

    explicit = main.DiscoveryRequest(
        user_id="subject-verified-1", query="linen", market_country_code="NG",
    )
    resolved = main._discovery_payload_with_profile_market(explicit, profile)
    assert resolved.market_country_code == "NG"
    assert resolved is explicit


def test_cultural_fail_closed_setting_does_not_change_npl_provider_optional_branch(monkeypatch):
    monkeypatch.setenv("CIRVANNA_ENVIRONMENT", "production")
    monkeypatch.delenv("NPL_SERVICE_URL", raising=False)
    monkeypatch.delenv("NPL_SERVICE_TOKEN", raising=False)
    monkeypatch.delenv("NPL_EVIDENCE_HMAC_SECRET", raising=False)
    assert main._load_persisted_npl_preferences(
        request_id="request-123", user_id="subject-1", product_id=P1,
        attributes=("material:linen",),
    ) == ()


def test_cultural_identity_internal_http_client_disables_environment_proxies_and_redirects(monkeypatch):
    import httpx

    captured = {}
    class FailingClient:
        def __init__(self, **kwargs):
            captured.update(kwargs)
        def __enter__(self):
            return self
        def __exit__(self, *_args):
            return False
        def post(self, *_args, **_kwargs):
            raise httpx.ConnectError("isolated test connection failure")

    monkeypatch.setenv("CIRVANNA_ENVIRONMENT", "production")
    monkeypatch.setenv("CULTURAL_IDENTITY_SERVICE_URL", "https://cultural.example.test")
    monkeypatch.setenv("CULTURAL_IDENTITY_SERVICE_TOKEN", "t" * 40)
    monkeypatch.setenv("CULTURAL_IDENTITY_HMAC_SECRET", "s" * 40)
    monkeypatch.setattr(main.httpx, "Client", FailingClient)
    with pytest.raises(main.HTTPException) as error:
        main._load_persisted_cultural_requirements(
            request_id="request-123", user_id="subject-1", product_id=P1,
            attributes=("material:linen",), attributes_complete=True,
        )
    assert error.value.status_code == 503
    assert captured["trust_env"] is False
    assert captured["follow_redirects"] is False


def test_catalog_and_commerce_reads_overlap_for_discovery(monkeypatch):
    """Independent source reads must overlap, while both remain mandatory."""
    from threading import Barrier

    rendezvous = Barrier(2)
    product_id = "catalog-product-1"

    class FakeResponse:
        status_code = 200

        def __init__(self, body):
            self._body = body

        def json(self):
            return self._body

    class FakeClient:
        def __init__(self, **_kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def get(self, url, **_kwargs):
            rendezvous.wait(timeout=2)
            if url.endswith("/products"):
                return FakeResponse({"items": [{"product_id": product_id, "status": "active"}]})
            return FakeResponse({"items": [{"catalog_product_id": product_id, "listing_id": "listing-1"}]})

    monkeypatch.setenv("CATALOG_SERVICE_URL", "https://catalog.example.test")
    monkeypatch.setenv("CATALOG_API_TOKEN", "catalog-read-token-with-at-least-32-bytes")
    monkeypatch.setenv("COMMERCE_API_URL", "https://commerce.example.test")
    monkeypatch.setenv("COMMERCE_MARKETPLACE_READ_TOKEN", "commerce-read-token-with-at-least-32-bytes")
    monkeypatch.setattr(main.httpx, "Client", FakeClient)

    products, offers = main._discover_catalog_and_offers(
        main.DiscoveryRequest(user_id="subject-1", query="cotton shirt", limit=10)
    )

    assert [item["product_id"] for item in products] == [product_id]
    assert [item["catalog_product_id"] for item in offers] == [product_id]
    metrics = main.app.state.request_metrics.render()
    assert 'dependency="catalog"' in metrics
    assert 'dependency="commerce"' in metrics
    assert "http_client_request_duration_seconds_bucket" in metrics
