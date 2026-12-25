from __future__ import annotations

import asyncio
import base64
import hashlib
import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi import HTTPException

from app import main


INTERNAL = "privacy-governance-internal-test-token-at-least-32-bytes"
PUBLISH = "privacy-policy-publisher-test-token-at-least-32-bytes"
REVIEW = "privacy-rights-review-test-token-at-least-32-bytes"


@pytest.fixture(autouse=True)
def configure_database(tmp_path, monkeypatch):
    url = "sqlite:///" + str(tmp_path / "privacy.db")
    monkeypatch.setenv("PRIVACY_GOVERNANCE_DATABASE_URL", url)
    monkeypatch.setenv("PRIVACY_GOVERNANCE_AUTO_CREATE_SCHEMA", "true")
    monkeypatch.setenv("PRIVACY_GOVERNANCE_INTERNAL_TOKEN", INTERNAL)
    monkeypatch.setenv("PRIVACY_POLICY_PUBLISH_TOKEN", PUBLISH)
    monkeypatch.setenv("PRIVACY_RIGHTS_REVIEW_TOKEN", REVIEW)
    monkeypatch.setenv("PRIVACY_APPROVED_MASKING_MODEL_SHA256", "a" * 64)
    main.Base.metadata.create_all(main._engine(url))
    yield
    main.Base.metadata.drop_all(main._engine(url))


@pytest.fixture
def client():
    with TestClient(main.app) as test_client:
        yield test_client


def internal():
    return {"Authorization": "Bearer " + INTERNAL}


def reviewer():
    return {"Authorization": "Bearer " + REVIEW}


def publisher():
    return {"Authorization": "Bearer " + PUBLISH}


def grant_payload(status="adults_only", guardian_reference=None):
    payload = {
        "subject_id": "customer-123",
        "consent_image_processing": True,
        "consent_click_it": True,
        "photographed_people_status": status,
        "photographed_people_consent_confirmed": status != "no_people",
        "consent_version": "click-it-privacy-v1",
    }
    if guardian_reference:
        payload["guardian_verification_reference"] = guardian_reference
    return payload

def grant_publication_consent(client, asset_id, status="no_people"):
    payload = grant_payload(status)
    payload["consent_publication"] = True
    payload["resource_id"] = asset_id
    response = client.post("/internal/v1/consents/grant", headers=internal(), json=payload)
    assert response.status_code == 200, response.text
    return {"subject_id": "customer-123", "consent_id": response.json()["consent_id"]}


def policy_bundle(signer, jurisdiction, **overrides):
    now = datetime.now(timezone.utc)
    data = {
        "jurisdiction": jurisdiction,
        "policy_version": "legal-review-v1",
        "effective_at": (now - timedelta(days=1)).isoformat(),
        "expires_at": (now + timedelta(days=30)).isoformat(),
        "guardian_consent_required_for_minor": False,
        "child_product_discovery_allowed": True,
        "lawful_basis_approved": True,
        "cross_border_transfer_allowed": True,
        "rights_response_deadline_hours": 168,
        "approved_by": "privacy-counsel-role",
        "legal_review_reference": "legal-review-ticket-123",
        "facial_recognition_allowed": False,
        "face_identity_analysis_allowed": False,
        "child_facial_identity_analysis_allowed": False,
        "child_behavioural_profiling_allowed": False,
        "public_unmasked_face_exposure_allowed": False,
        "image_retention_allowed": False,
        "public_sharing_allowed": False,
        "signature_base64": base64.b64encode(b"x" * 64).decode(),
    }
    data.update(overrides)
    model = main.PolicyBundleIn.model_validate(data)
    signature = signer.sign(main._canonical_policy_payload(model))
    data["signature_base64"] = base64.b64encode(signature).decode()
    return data


def configure_policy_key(monkeypatch):
    signer = Ed25519PrivateKey.generate()
    public_key = signer.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode()
    monkeypatch.setenv("PRIVACY_POLICY_BUNDLE_PUBLIC_KEY_PEM", public_key)
    return signer


def test_health_and_readiness_do_not_claim_missing_provider_readiness(client):
    assert client.get("/health").json()["status"] == "alive"
    ready = client.get("/ready")
    assert ready.status_code == 503
    assert ready.json()["ready"] is False
    assert ready.json()["jurisdiction_resolver_configured"] is False
    assert ready.json()["content_lifecycle_configured"] is False
    assert ready.json()["vision_privacy_attestation_configured"] is False


def test_readiness_probes_every_trusted_provider_instead_of_trusting_configuration(client, monkeypatch):
    configure_policy_key(monkeypatch)
    provider_names = {
        "JURISDICTION_RESOLVER",
        "CONTENT_LIFECYCLE",
        "GUARDIAN_VERIFICATION",
        "RIGHTS_AUTHORITY_VERIFICATION",
        "VISION_PRIVACY_ATTESTATION",
    }
    for name in provider_names:
        monkeypatch.setenv(name + "_API_URL", "https://" + name.lower().replace("_", "-") + ".example.test")
        monkeypatch.setenv(name + "_API_TOKEN", "provider-token-" + name.lower() + "-long-enough-for-test")

    calls = []

    class FakeResponse:
        def __init__(self, payload, status_code=200):
            self.payload = payload
            self.status_code = status_code

        def json(self):
            return self.payload

    class FakeAsyncClient:
        def __init__(self, **_kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        async def get(self, url, **kwargs):
            calls.append((url, kwargs["headers"]["Authorization"]))
            if "content-lifecycle" in url:
                return FakeResponse({"ready": False})
            return FakeResponse({"ready": True})

    monkeypatch.setattr(main.httpx, "AsyncClient", FakeAsyncClient)
    response = client.get("/ready")
    body = response.json()

    assert response.status_code == 503
    assert len(calls) == 5
    assert all(token.startswith("Bearer provider-token-") for _, token in calls)
    assert body["jurisdiction_resolver_configured"] is True
    assert body["jurisdiction_resolver_ready"] is True
    assert body["content_lifecycle_configured"] is True
    assert body["content_lifecycle_ready"] is False
    assert body["vision_privacy_attestation_ready"] is True
    assert body["ready"] is False
    assert body["status"] == "not_ready"


def test_readiness_returns_200_only_when_all_providers_and_policy_key_are_live(client, monkeypatch):
    configure_policy_key(monkeypatch)
    names = (
        "JURISDICTION_RESOLVER", "CONTENT_LIFECYCLE", "GUARDIAN_VERIFICATION",
        "RIGHTS_AUTHORITY_VERIFICATION", "VISION_PRIVACY_ATTESTATION",
    )
    for name in names:
        monkeypatch.setenv(name + "_API_URL", "https://" + name.lower().replace("_", "-") + ".example.test")
        monkeypatch.setenv(name + "_API_TOKEN", "provider-token-" + name.lower() + "-long-enough-for-test")

    class FakeResponse:
        status_code = 200

        def json(self):
            return {"ready": True}

    class FakeAsyncClient:
        def __init__(self, **_kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        async def get(self, _url, **_kwargs):
            return FakeResponse()

    monkeypatch.setattr(main.httpx, "AsyncClient", FakeAsyncClient)
    response = client.get("/ready")
    assert response.status_code == 200
    assert response.json()["ready"] is True
    assert response.json()["status"] == "ready"
    assert all(item["ready"] and item["configured"] for item in response.json()["providers"].values())


def test_readiness_rejects_provider_http_errors_and_malformed_health_payloads(client, monkeypatch):
    for name in (
        "JURISDICTION_RESOLVER", "CONTENT_LIFECYCLE", "GUARDIAN_VERIFICATION",
        "RIGHTS_AUTHORITY_VERIFICATION", "VISION_PRIVACY_ATTESTATION",
    ):
        monkeypatch.setenv(name + "_API_URL", "https://" + name.lower() + ".example.test")
        monkeypatch.setenv(name + "_API_TOKEN", "provider-token-" + name.lower() + "-long-enough-for-test")

    class FakeResponse:
        status_code = 200

        def json(self):
            return ["ready"]  # A list is not the provider readiness contract.

    class FakeAsyncClient:
        def __init__(self, **_kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        async def get(self, url, **_kwargs):
            if "jurisdiction-resolver" in url:
                raise main.httpx.ConnectError("provider offline")
            return FakeResponse()

    monkeypatch.setattr(main.httpx, "AsyncClient", FakeAsyncClient)
    response = client.get("/ready")
    body = response.json()
    assert body["ready"] is False
    assert body["jurisdiction_resolver_configured"] is True
    assert body["jurisdiction_resolver_ready"] is False
    assert body["guardian_verification_ready"] is False
    assert body["vision_privacy_attestation_ready"] is False


def test_publication_gate_requires_exact_digest_and_independent_human_review(client, monkeypatch):
    calls = []
    asset_digest = "c" * 64
    reviewed_at = datetime.now(timezone.utc).isoformat()

    async def verify(name, path, payload):
        calls.append((name, path, payload))
        return {
            "verified": True,
            "active": True,
            "asset_id": "asset-public-001",
            "asset_sha256": asset_digest,
            "human_privacy_review_passed": True,
            "human_reviewed_asset_sha256": asset_digest,
            "human_privacy_review_receipt_id": "human-review-receipt-001",
            "human_privacy_reviewer_ref": "reviewer-ref-001",
            "human_privacy_reviewed_at": reviewed_at,
            "attestation_id": "mask-attestation-000001",
            "all_detected_faces_masked": True,
            "unmasked_face_count": 0,
            "masking_applied_before_publication": True,
            "face_recognition_performed": False,
            "face_embeddings_created": False,
            "age_estimation_performed": False,
            "all_face_regions_processed": True,
            "masking_model_sha256": "a" * 64,
        }

    monkeypatch.setattr(main, "post_trusted", verify)
    consent = grant_publication_consent(client, "asset-public-001")
    response = client.post(
        "/internal/v1/privacy/assets/publication/evaluate",
        headers=internal(),
        json={
            "asset_id": "asset-public-001",
            **consent,
            "asset_sha256": asset_digest,
            "masking_attestation_id": "mask-attestation-000001",
            "target_surface": "community_feed",
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["decision"] == "PASS"
    assert body["asset_sha256"] == asset_digest
    assert body["human_privacy_review_passed"] is True
    assert body["human_privacy_review_receipt_id"] == "human-review-receipt-001"
    assert body["all_detected_faces_masked"] is True
    assert body["unmasked_face_count"] == 0
    assert body["face_recognition_performed"] is False
    assert body["age_estimation_performed"] is False
    assert calls[0][0] == "VISION_PRIVACY_ATTESTATION"
    assert calls[0][2]["asset_sha256"] == asset_digest
    assert calls[0][2]["require_exact_asset_digest_match"] is True
    assert calls[0][2]["require_independent_human_privacy_review"] is True
    assert calls[0][2]["required_masking_model_sha256"] == "a" * 64


def test_publication_gate_blocks_any_unmasked_face_or_identity_or_age_processing(client, monkeypatch):
    async def verify(_name, _path, _payload):
        return {
            "verified": True,
            "active": True,
            "asset_id": "asset-public-002",
            "attestation_id": "mask-attestation-000002",
            "all_detected_faces_masked": False,
            "unmasked_face_count": 1,
            "masking_applied_before_publication": True,
            "face_recognition_performed": False,
            "face_embeddings_created": False,
            "age_estimation_performed": False,
            "all_face_regions_processed": False,
            "masking_model_sha256": "b" * 64,
        }

    monkeypatch.setattr(main, "post_trusted", verify)
    consent = grant_publication_consent(client, "asset-public-002")
    response = client.post(
        "/internal/v1/privacy/assets/publication/evaluate",
        headers=internal(),
        json={
            "asset_id": "asset-public-002",
            **consent,
            "asset_sha256": "d" * 64,
            "masking_attestation_id": "mask-attestation-000002",
            "target_surface": "shared_link",
        },
    )
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "PUBLICATION_PRIVACY_ATTESTATION_NOT_VALID"


def test_publication_gate_fails_closed_when_vision_attestation_provider_is_missing(client, monkeypatch):
    monkeypatch.delenv("VISION_PRIVACY_ATTESTATION_API_URL", raising=False)
    monkeypatch.delenv("VISION_PRIVACY_ATTESTATION_API_TOKEN", raising=False)
    consent = grant_publication_consent(client, "asset-public-003")
    response = client.post(
        "/internal/v1/privacy/assets/publication/evaluate",
        headers=internal(),
        json={
            "asset_id": "asset-public-003",
            **consent,
            "asset_sha256": "e" * 64,
            "masking_attestation_id": "mask-attestation-000003",
            "target_surface": "public_profile",
        },
    )
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "VISION_PRIVACY_ATTESTATION_PROVIDER_NOT_CONFIGURED"



def test_consent_grant_is_purpose_bound_and_verifiable(client):
    response = client.post("/internal/v1/consents/grant", headers=internal(), json=grant_payload())
    assert response.status_code == 200, response.text
    receipt = response.json()
    assert receipt["active"] is True
    assert set(receipt["granted_scopes"]) == {
        "image_processing", "click_it", "photographed_people_adult_attestation"
    }
    verify = client.post(
        "/internal/v1/consents/verify",
        headers=internal(),
        json={
            "subject_id": "customer-123",
            "consent_id": receipt["consent_id"],
            "required_scopes": ["image_processing", "click_it", "photographed_people_adult_attestation"],
        },
    )
    assert verify.status_code == 200
    assert verify.json()["verified"] is True
    assert verify.json()["guardian_authority_verified"] is False




@pytest.mark.parametrize("status", ["adults_only", "contains_minor"])
def test_visible_people_require_explicit_permission_attestation(client, status):
    payload = grant_payload(status)
    payload["photographed_people_consent_confirmed"] = False
    response = client.post("/internal/v1/consents/grant", headers=internal(), json=payload)
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "PHOTOGRAPHED_PEOPLE_CONSENT_REQUIRED"


def test_consent_requires_both_explicit_click_it_acceptances(client):
    payload = grant_payload()
    payload["consent_click_it"] = False
    response = client.post("/internal/v1/consents/grant", headers=internal(), json=payload)
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "EXPLICIT_CLICK_IT_CONSENT_REQUIRED"


def test_minor_consent_fails_closed_when_guardian_reference_is_missing(client, monkeypatch):
    calls = []

    async def forbidden_provider(*args, **kwargs):
        calls.append((args, kwargs))
        raise AssertionError("Guardian provider must not be called without an authority reference.")

    monkeypatch.setattr(main, "post_trusted", forbidden_provider)
    response = client.post(
        "/internal/v1/consents/grant",
        headers=internal(),
        json=grant_payload("contains_minor"),
    )
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "GUARDIAN_AUTHORITY_NOT_VERIFIED"
    assert calls == []


def test_minor_consent_never_grants_guardian_scope_from_a_checkbox_or_reference_alone(client, monkeypatch):
    async def absent_provider(*_args, **_kwargs):
        raise HTTPException(503, detail={"code": "GUARDIAN_VERIFICATION_PROVIDER_NOT_CONFIGURED"})

    monkeypatch.setattr(main, "post_trusted", absent_provider)
    response = client.post(
        "/internal/v1/consents/grant",
        headers=internal(),
        json=grant_payload("contains_minor", guardian_reference="guardian-case-reference-123"),
    )
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "GUARDIAN_VERIFICATION_PROVIDER_NOT_CONFIGURED"


def test_minor_consent_adds_guardian_scope_only_after_verified_provider_receipt(client, monkeypatch):
    calls = []

    async def verified_provider(name, path, payload):
        calls.append((name, path, payload))
        return {
            "verified": True,
            "active": True,
            "guardian_authority_verified": True,
            "subject_id": "customer-123",
            "purpose": "cirvanna_click_it_photographed_minor",
        }

    monkeypatch.setattr(main, "post_trusted", verified_provider)
    response = client.post(
        "/internal/v1/consents/grant",
        headers=internal(),
        json=grant_payload("contains_minor", guardian_reference="guardian-case-reference-123"),
    )
    assert response.status_code == 200
    receipt = response.json()
    assert receipt["guardian_authority_verified"] is True
    assert "guardian_authorized" in receipt["granted_scopes"]
    assert "photographed_people_minor_attestation" in receipt["granted_scopes"]
    assert calls[0][0] == "GUARDIAN_VERIFICATION"


def test_consent_revocation_is_immediate_and_irreversible_for_that_receipt(client):
    grant = client.post("/internal/v1/consents/grant", headers=internal(), json=grant_payload()).json()
    revoked = client.post(
        f"/internal/v1/consents/{grant['consent_id']}/revoke",
        headers=internal(),
        json={"subject_id": "customer-123", "reason_code": "user_request"},
    )
    assert revoked.status_code == 200
    verify = client.post(
        "/internal/v1/consents/verify",
        headers=internal(),
        json={
            "subject_id": "customer-123",
            "consent_id": grant["consent_id"],
            "required_scopes": ["image_processing", "click_it"],
        },
    )
    assert verify.status_code == 200
    assert verify.json()["verified"] is False


def test_consent_verification_binds_subject_and_resource(client):
    grant = client.post(
        "/internal/v1/consents/grant",
        headers=internal(),
        json={**grant_payload(), "resource_id": "twin-123"},
    ).json()
    wrong_subject = client.post(
        "/internal/v1/consents/verify",
        headers=internal(),
        json={"subject_id": "another-user", "consent_id": grant["consent_id"], "required_scopes": ["click_it"]},
    )
    wrong_resource = client.post(
        "/internal/v1/consents/verify",
        headers=internal(),
        json={"subject_id": "customer-123", "consent_id": grant["consent_id"], "required_scopes": ["click_it"], "resource_id": "twin-999"},
    )
    assert wrong_subject.json()["verified"] is False
    assert wrong_resource.json()["verified"] is False


def test_policy_publisher_requires_a_valid_ed25519_signature(client, monkeypatch):
    signer = configure_policy_key(monkeypatch)
    payload = policy_bundle(signer, "JUR-A")
    response = client.post("/internal/v1/privacy/policies", headers=publisher(), json=payload)
    assert response.status_code == 200, response.text
    assert response.json()["signature_verified"] is True
    invalid = dict(payload)
    invalid["policy_version"] = "tampered-v2"
    invalid["lawful_basis_approved"] = False
    response = client.post("/internal/v1/privacy/policies", headers=publisher(), json=invalid)
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "POLICY_SIGNATURE_INVALID"


def test_unsafe_policy_bundle_cannot_be_published(client, monkeypatch):
    signer = configure_policy_key(monkeypatch)
    payload = policy_bundle(signer, "JUR-A", facial_recognition_allowed=True)
    response = client.post("/internal/v1/privacy/policies", headers=publisher(), json=payload)
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "UNSAFE_PRIVACY_POLICY_CANNOT_BE_PUBLISHED"


def test_unknown_or_incomplete_jurisdiction_resolution_blocks_click_it(client, monkeypatch):
    async def incomplete(*_args, **_kwargs):
        return {
            "jurisdiction_resolution_complete": False,
            "applicable_jurisdictions": [],
            "policy_conflicts_resolved": False,
        }

    monkeypatch.setattr(main, "post_trusted", incomplete)
    response = client.post(
        "/internal/v1/privacy/click-it/evaluate",
        headers=internal(),
        json={
            "subject_id": "customer-123",
            "service": "cirvanna-click-it",
            "purpose": "visual_product_discovery",
            "photographed_people_status": "adults_only",
            "requested_retention_seconds": 0,
            "requested_public_display": False,
            "prohibited_processing": [
                "facial_recognition", "face_identity_analysis", "face_embeddings",
                "identity_matching", "sensitive_trait_inference",
                "child_behavioural_profiling", "child_facial_identity_analysis",
            ],
            "jurisdiction_resolution": {"do_not_trust_client_country_claims": True},
        },
    )
    assert response.status_code == 200
    assert response.json()["decision"] == "BLOCK"
    assert response.json()["jurisdiction_resolution_complete"] is False
    assert response.json()["subject_id"] == "customer-123"
    assert response.json()["service"] == "cirvanna-click-it"
    assert response.json()["purpose"] == "visual_product_discovery"


def test_multi_jurisdiction_uses_stricter_guardian_policy(client, monkeypatch):
    signer = configure_policy_key(monkeypatch)
    for code, guardian in [("JUR-A", False), ("JUR-B", True)]:
        payload = policy_bundle(signer, code, guardian_consent_required_for_minor=guardian)
        response = client.post("/internal/v1/privacy/policies", headers=publisher(), json=payload)
        assert response.status_code == 200, response.text

    async def resolver(*_args, **_kwargs):
        return {
            "jurisdiction_resolution_complete": True,
            "policy_conflicts_resolved": True,
            "applicable_jurisdictions": ["JUR-A", "JUR-B"],
            "controller_establishments": ["controller-A"],
            "processor_establishments": ["processor-A"],
            "processing_locations": ["region-A", "region-B"],
            "storage_locations": ["region-A"],
            "transfer_paths": [{"from": "processor-a", "to": "processor-b", "allowed": True}],
        }

    monkeypatch.setattr(main, "post_trusted", resolver)
    response = client.post(
        "/internal/v1/privacy/click-it/evaluate",
        headers=internal(),
        json={
            "subject_id": "customer-123",
            "service": "cirvanna-click-it",
            "purpose": "visual_product_discovery",
            "photographed_people_status": "contains_minor",
            "capture_jurisdiction_hint": "untrusted user-entered place",
            "capture_jurisdiction_hint_is_unverified": True,
            "requested_retention_seconds": 0,
            "requested_public_display": False,
            "prohibited_processing": [
                "facial_recognition", "face_identity_analysis", "face_embeddings",
                "identity_matching", "sensitive_trait_inference",
                "child_behavioural_profiling", "child_facial_identity_analysis",
            ],
            "jurisdiction_resolution": {"do_not_trust_client_country_claims": True},
        },
    )
    assert response.status_code == 200
    result = response.json()
    assert result["decision"] == "PASS"
    assert result["subject_id"] == "customer-123"
    assert result["service"] == "cirvanna-click-it"
    assert result["purpose"] == "visual_product_discovery"
    assert result["applicable_jurisdictions"] == ["JUR-A", "JUR-B"]
    assert result["guardian_consent_required"] is True
    assert result["retention_seconds"] == 0
    assert result["facial_recognition_allowed"] is False
    assert result["public_unmasked_face_exposure_allowed"] is False
    assert result["rights_response_deadline_hours"] == 168


def test_policy_missing_for_one_overlapping_jurisdiction_blocks(client, monkeypatch):
    signer = configure_policy_key(monkeypatch)
    payload = policy_bundle(signer, "JUR-A")
    assert client.post("/internal/v1/privacy/policies", headers=publisher(), json=payload).status_code == 200

    async def resolver(*_args, **_kwargs):
        return {
            "jurisdiction_resolution_complete": True,
            "policy_conflicts_resolved": True,
            "applicable_jurisdictions": ["JUR-A", "JUR-B"],
            "controller_establishments": ["controller-A"],
            "processor_establishments": ["processor-A"],
            "processing_locations": ["region-A"],
            "storage_locations": ["region-A"],
            "transfer_paths": [],
        }

    monkeypatch.setattr(main, "post_trusted", resolver)
    body = {
        "subject_id": "customer-123",
        "service": "cirvanna-click-it",
        "purpose": "visual_product_discovery",
        "photographed_people_status": "adults_only",
        "requested_retention_seconds": 0,
        "requested_public_display": False,
        "prohibited_processing": [
            "facial_recognition", "face_identity_analysis", "face_embeddings",
            "identity_matching", "sensitive_trait_inference",
            "child_behavioural_profiling", "child_facial_identity_analysis",
        ],
        "jurisdiction_resolution": {},
    }
    result = client.post("/internal/v1/privacy/click-it/evaluate", headers=internal(), json=body).json()
    assert result["decision"] == "BLOCK"
    assert "CURRENT_SIGNED_POLICY_MISSING_OR_EXPIRED" in result["block_reasons"]


def test_rights_request_requires_asset_registry_and_urgent_quarantine_ack(client, monkeypatch):
    calls = []

    async def content(name, path, payload):
        calls.append((name, path, payload))
        if path.endswith("/resolve"):
            return {"found": True, "active": True, "asset_id": "asset-opaque-001"}
        if path.endswith("/quarantine"):
            return {"quarantined": True, "unpublished": True}
        raise AssertionError(path)

    monkeypatch.setattr(main, "post_trusted", content)
    response = client.post(
        "/internal/v1/image-rights/requests",
        headers=internal(),
        json={
            "asset_reference": "cirvanna-share-1234",
            "request_type": "report",
            "reason_code": "possible_minor",
            "requester_relationship": "parent_guardian",
        },
    )
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["status"] == "quarantined"
    assert result["quarantined"] is True
    assert len(result["status_token"]) >= 24
    assert len(calls) == 3
    assert calls[0][0] == "CONTENT_LIFECYCLE"
    assert calls[0][1].endswith("/resolve")
    assert calls[1][0] == "JURISDICTION_RESOLVER"
    assert calls[1][1].endswith("/jurisdictions/resolve")
    assert calls[2][0] == "CONTENT_LIFECYCLE"
    assert calls[2][1].endswith("/quarantine")


def test_urgent_rights_report_is_not_acknowledged_without_unpublish_confirmation(client, monkeypatch):
    async def content(_name, path, _payload):
        if path.endswith("/resolve"):
            return {"found": True, "active": True, "asset_id": "asset-opaque-002"}
        return {"quarantined": True, "unpublished": False}

    monkeypatch.setattr(main, "post_trusted", content)
    response = client.post(
        "/internal/v1/image-rights/requests",
        headers=internal(),
        json={
            "asset_reference": "cirvanna-share-5678",
            "request_type": "removal",
            "reason_code": "unmasked_face",
            "requester_relationship": "photographed_person",
        },
    )
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "IMAGE_RIGHTS_QUARANTINE_NOT_CONFIRMED"


def test_rights_status_token_is_one_time_and_only_its_hash_is_stored(client, monkeypatch):
    async def content(_name, path, _payload):
        if path.endswith("/resolve"):
            return {"found": True, "active": True, "asset_id": "asset-opaque-003"}
        return {"quarantined": True, "unpublished": True}

    monkeypatch.setattr(main, "post_trusted", content)
    created = client.post(
        "/internal/v1/image-rights/requests",
        headers=internal(),
        json={
            "asset_reference": "cirvanna-share-9012",
            "request_type": "report",
            "reason_code": "possible_minor",
            "requester_relationship": "other",
        },
    ).json()
    status = client.get(
        f"/internal/v1/image-rights/requests/{created['request_id']}",
        headers={**internal(), "X-Requester-Status-Token": created["status_token"]},
    )
    assert status.status_code == 200
    assert status.json()["quarantined"] is True
    assert status.json()["triage_due_at"]
    assert status.json()["legal_response_due_at"] is None
    assert status.json()["deadline_basis"] == "jurisdiction_unresolved_platform_triage"
    wrong = client.get(
        f"/internal/v1/image-rights/requests/{created['request_id']}",
        headers={**internal(), "X-Requester-Status-Token": "wrong-token-value-long-enough-123"},
    )
    assert wrong.status_code == 404


def test_rights_approval_requires_verified_authority_and_full_deletion_propagation(client, monkeypatch):
    authority_confirmed = False
    deletion_requests = []
    async def content(name, path, payload):
        if name == "RIGHTS_AUTHORITY_VERIFICATION":
            return {
                "verified": True, "active": True,
                "request_id": payload["request_id"],
                "asset_id": payload["asset_id"],
                "requester_relationship": payload["requester_relationship"],
                "authority_confirmed": authority_confirmed,
            }
        if path.endswith("/resolve"):
            return {"found": True, "active": True, "asset_id": "asset-opaque-004"}
        deletion_requests.append(payload)
        return {
            "propagation_complete": True,
            "request_id": payload["request_id"],
            "asset_id": "asset-opaque-004",
            "deleted_surfaces": sorted(main.REQUIRED_REMOVAL_SURFACES),
        }

    monkeypatch.setattr(main, "post_trusted", content)
    created = client.post(
        "/internal/v1/image-rights/requests",
        headers=internal(),
        json={
            "asset_reference": "cirvanna-share-3456",
            "request_type": "removal",
            "reason_code": "privacy_concern",
            "requester_relationship": "photographed_person",
        },
    ).json()
    denied = client.post(
        f"/internal/v1/image-rights/requests/{created['request_id']}/review",
        headers=reviewer(),
        json={"decision": "approve", "verification_reference": "verification-ticket-123", "resolution_code": "privacy-approved"},
    )
    assert denied.status_code == 403
    authority_confirmed = True
    approved = client.post(
        f"/internal/v1/image-rights/requests/{created['request_id']}/review",
        headers=reviewer(),
        json={"decision": "approve", "verification_reference": "verification-ticket-123", "resolution_code": "privacy-approved"},
    )
    assert approved.status_code == 200
    assert approved.json()["deletion_propagated"] is True
    assert approved.json()["status"] == "completed"
    assert deletion_requests == [{
        "request_id": created["request_id"],
        "resolution_code": "privacy-approved",
        "delete_derivatives": True,
        "delete_object_versions": True,
        "purge_backups_when_permitted": True,
        "respect_backup_retention_and_legal_holds": True,
        "invalidate_caches": True,
        "unpublish_shared_links": True,
    }]


@pytest.mark.parametrize("missing_surface", ["object_versions", "backups"])
def test_rights_review_does_not_mark_completed_when_any_version_or_backup_surface_is_unconfirmed(client, monkeypatch, missing_surface):
    async def content(name, path, payload):
        if name == "RIGHTS_AUTHORITY_VERIFICATION":
            return {
                "verified": True, "active": True,
                "request_id": payload["request_id"],
                "asset_id": payload["asset_id"],
                "requester_relationship": payload["requester_relationship"],
                "authority_confirmed": True,
            }
        if path.endswith("/resolve"):
            return {"found": True, "active": True, "asset_id": "asset-opaque-005"}
        # A provider-level "complete" flag must not hide omission of either
        # historical object versions or backup copies independently.
        reported_surfaces = sorted(main.REQUIRED_REMOVAL_SURFACES - {missing_surface})
        return {
            "propagation_complete": True,
            "request_id": payload["request_id"],
            "asset_id": "asset-opaque-005",
            "deleted_surfaces": reported_surfaces,
        }

    monkeypatch.setattr(main, "post_trusted", content)
    created = client.post(
        "/internal/v1/image-rights/requests",
        headers=internal(),
        json={
            "asset_reference": "cirvanna-share-7890",
            "request_type": "removal",
            "reason_code": "privacy_concern",
            "requester_relationship": "photographed_person",
        },
    ).json()
    response = client.post(
        f"/internal/v1/image-rights/requests/{created['request_id']}/review",
        headers=reviewer(),
        json={"decision": "approve", "verification_reference": "verification-ticket-456", "resolution_code": "privacy-approved"},
    )
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "IMAGE_RIGHTS_DELETION_PROPAGATION_INCOMPLETE"


@pytest.mark.parametrize("mismatched_field", ["request_id", "asset_id"])
def test_rights_review_rejects_deletion_receipt_for_different_request_or_asset(client, monkeypatch, mismatched_field):
    async def content_provider(name, path, payload):
        if name == "RIGHTS_AUTHORITY_VERIFICATION":
            return {
                "verified": True, "active": True,
                "request_id": payload["request_id"],
                "asset_id": payload["asset_id"],
                "requester_relationship": payload["requester_relationship"],
                "authority_confirmed": True,
            }
        if path.endswith("/resolve"):
            return {"found": True, "active": True, "asset_id": "asset-opaque-006"}
        receipt = {
            "propagation_complete": True,
            "request_id": payload["request_id"],
            "asset_id": "asset-opaque-006",
            "deleted_surfaces": sorted(main.REQUIRED_REMOVAL_SURFACES),
        }
        receipt[mismatched_field] = "different-" + mismatched_field
        return receipt

    monkeypatch.setattr(main, "post_trusted", content_provider)
    created = client.post(
        "/internal/v1/image-rights/requests",
        headers=internal(),
        json={
            "asset_reference": "cirvanna-share-identity-006",
            "request_type": "removal",
            "reason_code": "privacy_concern",
            "requester_relationship": "photographed_person",
        },
    ).json()
    response = client.post(
        f"/internal/v1/image-rights/requests/{created['request_id']}/review",
        headers=reviewer(),
        json={"decision": "approve", "verification_reference": "verification-ticket-006", "resolution_code": "privacy-approved"},
    )
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "IMAGE_RIGHTS_DELETION_PROPAGATION_INCOMPLETE"
    status = client.get(
        f"/internal/v1/image-rights/requests/{created['request_id']}",
        headers={**internal(), "X-Requester-Status-Token": created["status_token"]},
    )
    assert status.status_code == 200
    assert status.json()["status"] == "under_review"


def test_rights_review_rejects_malformed_deletion_surface_entries(client, monkeypatch):
    async def content_provider(name, path, payload):
        if name == "RIGHTS_AUTHORITY_VERIFICATION":
            return {
                "verified": True, "active": True,
                "request_id": payload["request_id"],
                "asset_id": payload["asset_id"],
                "requester_relationship": payload["requester_relationship"],
                "authority_confirmed": True,
            }
        if path.endswith("/resolve"):
            return {"found": True, "active": True, "asset_id": "asset-opaque-007"}
        return {
            "propagation_complete": True,
            "request_id": payload["request_id"],
            "asset_id": "asset-opaque-007",
            "deleted_surfaces": [*sorted(main.REQUIRED_REMOVAL_SURFACES), {"surface": "backups"}],
        }

    monkeypatch.setattr(main, "post_trusted", content_provider)
    created = client.post(
        "/internal/v1/image-rights/requests",
        headers=internal(),
        json={
            "asset_reference": "cirvanna-share-malformed-007",
            "request_type": "removal",
            "reason_code": "privacy_concern",
            "requester_relationship": "photographed_person",
        },
    ).json()
    response = client.post(
        f"/internal/v1/image-rights/requests/{created['request_id']}/review",
        headers=reviewer(),
        json={"decision": "approve", "verification_reference": "verification-ticket-007", "resolution_code": "privacy-approved"},
    )
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "IMAGE_RIGHTS_DELETION_PROPAGATION_INCOMPLETE"


def test_image_rights_rejects_external_urls_and_uploaded_data(client):
    response = client.post(
        "/internal/v1/image-rights/requests",
        headers=internal(),
        json={
            "asset_reference": "https://external.example/photo.jpg",
            "request_type": "removal",
            "reason_code": "privacy_concern",
            "requester_relationship": "photographed_person",
            "image_bytes": "not-accepted",
        },
    )
    assert response.status_code == 422


def test_internal_and_reviewer_endpoints_require_separate_tokens(client):
    assert client.post("/internal/v1/consents/verify", json={}).status_code == 401
    assert client.get("/internal/v1/image-rights/queue", headers=internal()).status_code == 401
    assert client.post("/internal/v1/privacy/policies", headers=reviewer(), json={}).status_code == 401


def test_rights_request_uses_strictest_current_signed_jurisdiction_deadline(client, monkeypatch):
    signer = configure_policy_key(monkeypatch)
    for code, deadline in [("JUR-A", 72), ("JUR-B", 12)]:
        policy = policy_bundle(signer, code, rights_response_deadline_hours=deadline)
        published = client.post("/internal/v1/privacy/policies", headers=publisher(), json=policy)
        assert published.status_code == 200, published.text

    async def providers(name, path, payload):
        if name == "CONTENT_LIFECYCLE" and path.endswith("/resolve"):
            return {"found": True, "active": True, "asset_id": "asset-deadline-001"}
        if name == "JURISDICTION_RESOLVER":
            return {
                "jurisdiction_resolution_complete": True,
                "policy_conflicts_resolved": True,
                "applicable_jurisdictions": ["JUR-A", "JUR-B"],
                "controller_establishments": ["controller-A"],
                "processor_establishments": ["processor-A"],
                "processing_locations": ["region-A"],
                "storage_locations": ["region-A"],
                "transfer_paths": [{"from": "region-A", "to": "region-A", "allowed": True}],
            }
        raise AssertionError((name, path))

    monkeypatch.setattr(main, "post_trusted", providers)
    created = client.post(
        "/internal/v1/image-rights/requests",
        headers=internal(),
        json={
            "asset_reference": "cirvanna-share-deadline",
            "request_type": "removal",
            "reason_code": "privacy_concern",
            "requester_relationship": "photographed_person",
        },
    )
    assert created.status_code == 200, created.text
    status = client.get(
        f"/internal/v1/image-rights/requests/{created.json()['request_id']}",
        headers={**internal(), "X-Requester-Status-Token": created.json()["status_token"]},
    )
    assert status.status_code == 200
    result = status.json()
    assert result["deadline_basis"] == "resolved_signed_jurisdiction_policy"
    assert result["applicable_jurisdictions"] == ["JUR-A", "JUR-B"]
    assert result["legal_response_due_at"] is not None
    triage_due = datetime.fromisoformat(result["triage_due_at"])
    legal_due = datetime.fromisoformat(result["legal_response_due_at"])
    assert triage_due < legal_due


def test_publication_gate_fails_closed_without_approved_masking_model_pin(client, monkeypatch):
    monkeypatch.delenv("PRIVACY_APPROVED_MASKING_MODEL_SHA256", raising=False)

    async def must_not_call(*_args, **_kwargs):
        raise AssertionError("attestation provider must not be called without an approved model pin")

    monkeypatch.setattr(main, "post_trusted", must_not_call)
    consent = grant_publication_consent(client, "asset-public-no-pin")
    response = client.post(
        "/internal/v1/privacy/assets/publication/evaluate",
        headers=internal(),
        json={
            "asset_id": "asset-public-no-pin",
            **consent,
            "asset_sha256": "f" * 64,
            "masking_attestation_id": "mask-attestation-no-pin",
            "target_surface": "marketplace",
        },
    )
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "APPROVED_MASKING_MODEL_PIN_NOT_CONFIGURED"


def test_publication_gate_rejects_attestation_for_different_asset_bytes(client, monkeypatch):
    async def verify(_name, _path, _payload):
        return {
            "verified": True,
            "active": True,
            "asset_id": "asset-public-digest-mismatch",
            "asset_sha256": "0" * 64,
            "human_privacy_review_passed": True,
            "human_reviewed_asset_sha256": "0" * 64,
            "human_privacy_review_receipt_id": "human-review-receipt-002",
            "human_privacy_reviewer_ref": "reviewer-ref-002",
            "human_privacy_reviewed_at": datetime.now(timezone.utc).isoformat(),
            "attestation_id": "mask-attestation-digest-mismatch",
            "all_detected_faces_masked": True,
            "unmasked_face_count": 0,
            "masking_applied_before_publication": True,
            "face_recognition_performed": False,
            "face_embeddings_created": False,
            "age_estimation_performed": False,
            "all_face_regions_processed": True,
            "masking_model_sha256": "a" * 64,
        }

    monkeypatch.setattr(main, "post_trusted", verify)
    consent = grant_publication_consent(client, "asset-public-digest-mismatch")
    response = client.post(
        "/internal/v1/privacy/assets/publication/evaluate",
        headers=internal(),
        json={
            "asset_id": "asset-public-digest-mismatch",
            **consent,
            "asset_sha256": "1" * 64,
            "masking_attestation_id": "mask-attestation-digest-mismatch",
            "target_surface": "marketplace",
        },
    )
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "PUBLICATION_PRIVACY_ATTESTATION_NOT_VALID"


def test_publication_gate_rejects_missing_independent_human_review_provenance(client, monkeypatch):
    async def verify(_name, _path, _payload):
        return {
            "verified": True,
            "active": True,
            "asset_id": "asset-public-review-missing",
            "asset_sha256": "2" * 64,
            "human_privacy_review_passed": True,
            "human_reviewed_asset_sha256": "2" * 64,
            "human_privacy_review_receipt_id": "short",
            "human_privacy_reviewer_ref": "reviewer-ref-003",
            "human_privacy_reviewed_at": datetime.now(timezone.utc).isoformat(),
            "attestation_id": "mask-attestation-review-missing",
            "all_detected_faces_masked": True,
            "unmasked_face_count": 0,
            "masking_applied_before_publication": True,
            "face_recognition_performed": False,
            "face_embeddings_created": False,
            "age_estimation_performed": False,
            "all_face_regions_processed": True,
            "masking_model_sha256": "a" * 64,
        }

    monkeypatch.setattr(main, "post_trusted", verify)
    consent = grant_publication_consent(client, "asset-public-review-missing")
    response = client.post(
        "/internal/v1/privacy/assets/publication/evaluate",
        headers=internal(),
        json={
            "asset_id": "asset-public-review-missing",
            **consent,
            "asset_sha256": "2" * 64,
            "masking_attestation_id": "mask-attestation-review-missing",
            "target_surface": "shared_link",
        },
    )
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "PUBLICATION_PRIVACY_ATTESTATION_NOT_VALID"


def test_publication_gate_requires_asset_digest(client):
    response = client.post(
        "/internal/v1/privacy/assets/publication/evaluate",
        headers=internal(),
        json={
            "asset_id": "asset-public-no-digest",
            "subject_id": "customer-123",
            "consent_id": "consent-public-no-digest",
            "masking_attestation_id": "mask-attestation-no-digest",
            "target_surface": "public_profile",
        },
    )
    assert response.status_code == 422


@pytest.mark.parametrize("invalid_pin", [None, "x" * 64, "a" * 63])
def test_readiness_fails_without_valid_approved_masking_model_pin(client, monkeypatch, invalid_pin):
    configure_policy_key(monkeypatch)

    async def healthy_provider(_name):
        return True, True

    monkeypatch.setattr(main, "probe_trusted_service_ready", healthy_provider)
    if invalid_pin is None:
        monkeypatch.delenv("PRIVACY_APPROVED_MASKING_MODEL_SHA256", raising=False)
    else:
        monkeypatch.setenv("PRIVACY_APPROVED_MASKING_MODEL_SHA256", invalid_pin)

    response = client.get("/ready")
    assert response.status_code == 503
    assert response.json()["ready"] is False
    assert response.json()["approved_masking_model_pin_configured"] is False


def test_publication_gate_requires_current_asset_scoped_consent_before_masking_provider(client, monkeypatch):
    asset_id = "asset-public-consent-revoked"
    consent = grant_publication_consent(client, asset_id)
    revoked = client.post(
        f"/internal/v1/consents/{consent['consent_id']}/revoke",
        headers=internal(),
        json={"subject_id": "customer-123", "reason_code": "user_request"},
    )
    assert revoked.status_code == 200

    async def must_not_call(*_args, **_kwargs):
        raise AssertionError("masking provider must not be called after consent revocation")

    monkeypatch.setattr(main, "post_trusted", must_not_call)
    response = client.post(
        "/internal/v1/privacy/assets/publication/evaluate",
        headers=internal(),
        json={
            "asset_id": asset_id,
            "asset_sha256": "3" * 64,
            **consent,
            "masking_attestation_id": "mask-attestation-revoked",
            "target_surface": "shared_link",
        },
    )
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "PUBLICATION_CONSENT_NOT_VALID"


def test_publication_gate_rejects_minor_media_even_with_guardian_consent(client, monkeypatch):
    asset_id = "asset-public-minor-001"
    with main._session_factory(main.database_url())() as db:
        db.add(main.ConsentRecord(
            consent_id="consent-minor-public-001",
            subject_id="customer-123",
            resource_id=asset_id,
            granted_scopes=["image_processing", "click_it", "public_media_publication", "photographed_people_minor_attestation"],
            photographed_people_status="contains_minor",
            consent_version="click-it-privacy-v1",
            active=True,
            guardian_authority_verified=True,
        ))
        db.commit()

    async def must_not_call(*_args, **_kwargs):
        raise AssertionError("minor media must be rejected before masking provider invocation")

    monkeypatch.setattr(main, "post_trusted", must_not_call)
    response = client.post(
        "/internal/v1/privacy/assets/publication/evaluate",
        headers=internal(),
        json={
            "asset_id": asset_id,
            "asset_sha256": "4" * 64,
            "subject_id": "customer-123",
            "consent_id": "consent-minor-public-001",
            "masking_attestation_id": "mask-attestation-minor-001",
            "target_surface": "community_feed",
        },
    )
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "MINOR_MEDIA_PUBLICATION_PROHIBITED"


def test_publication_gate_success_returns_exact_active_consent_and_masking_provenance(client, monkeypatch):
    asset_id = "asset-public-success-001"
    consent = grant_publication_consent(client, asset_id, status="adults_only")
    model_digest = "a" * 64

    async def verify(_name, _path, _payload):
        return {
            "verified": True,
            "active": True,
            "asset_id": asset_id,
            "asset_sha256": "5" * 64,
            "human_privacy_review_passed": True,
            "human_reviewed_asset_sha256": "5" * 64,
            "human_privacy_review_receipt_id": "human-review-receipt-005",
            "human_privacy_reviewer_ref": "reviewer-ref-005",
            "human_privacy_reviewed_at": datetime.now(timezone.utc).isoformat(),
            "attestation_id": "mask-attestation-success-005",
            "all_detected_faces_masked": True,
            "unmasked_face_count": 0,
            "masking_applied_before_publication": True,
            "face_recognition_performed": False,
            "face_embeddings_created": False,
            "age_estimation_performed": False,
            "all_face_regions_processed": True,
            "masking_model_sha256": model_digest,
        }

    monkeypatch.setattr(main, "post_trusted", verify)
    response = client.post(
        "/internal/v1/privacy/assets/publication/evaluate",
        headers=internal(),
        json={
            "asset_id": asset_id,
            "asset_sha256": "5" * 64,
            **consent,
            "masking_attestation_id": "mask-attestation-success-005",
            "target_surface": "merchant_surface",
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["decision"] == "PASS"
    assert body["consent_id"] == consent["consent_id"]
    assert body["consent_resource_id"] == asset_id
    assert body["subject_id"] == "customer-123"
    assert body["target_surface"] == "merchant_surface"



def test_click_it_consent_does_not_imply_publication_consent(client, monkeypatch):
    asset_id = "asset-public-no-public-consent"
    payload = grant_payload("no_people")
    payload["resource_id"] = asset_id
    granted = client.post("/internal/v1/consents/grant", headers=internal(), json=payload)
    assert granted.status_code == 200

    async def must_not_call(*_args, **_kwargs):
        raise AssertionError("masking provider must not be called without explicit publication consent")

    monkeypatch.setattr(main, "post_trusted", must_not_call)
    response = client.post(
        "/internal/v1/privacy/assets/publication/evaluate",
        headers=internal(),
        json={
            "asset_id": asset_id,
            "asset_sha256": "6" * 64,
            "subject_id": "customer-123",
            "consent_id": granted.json()["consent_id"],
            "masking_attestation_id": "mask-attestation-no-public-consent",
            "target_surface": "shared_link",
        },
    )
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "PUBLICATION_CONSENT_SCOPE_MISMATCH"

def test_content_lifecycle_delete_reuses_rights_request_id_as_idempotency_key(monkeypatch):
    monkeypatch.setenv("CONTENT_LIFECYCLE_API_URL", "https://content-lifecycle.example.test")
    monkeypatch.setenv("CONTENT_LIFECYCLE_API_TOKEN", "content-lifecycle-test-token-long-enough")

    calls = []

    class FakeResponse:
        status_code = 200

        @staticmethod
        def json():
            return {"accepted": True}

    class FakeAsyncClient:
        def __init__(self, **_kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return False

        async def post(self, url, *, headers, json):
            calls.append((url, headers, json))
            return FakeResponse()

    monkeypatch.setattr(main.httpx, "AsyncClient", FakeAsyncClient)

    request_id = "8a5d9a4e-6b8c-4b7e-a95a-8e20a7a7c501"
    deletion_payload = {"request_id": request_id, "delete_derivatives": True}
    asyncio.run(main.post_trusted(
        "CONTENT_LIFECYCLE",
        "/internal/v1/assets/asset-opaque-004/delete",
        deletion_payload,
    ))
    asyncio.run(main.post_trusted(
        "CONTENT_LIFECYCLE",
        "/internal/v1/assets/asset-opaque-004/resolve",
        {"request_id": request_id},
    ))

    assert calls[0][1]["Idempotency-Key"] == request_id
    assert calls[0][2] == deletion_payload
    assert "Idempotency-Key" not in calls[1][1]

