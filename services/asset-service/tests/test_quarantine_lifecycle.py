from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app import main

TOKEN = "asset-service-quarantine-test-token-at-least-32-bytes"
ROOT_ID = "00000000-0000-4000-8000-000000000101"
CHILD_ID = "00000000-0000-4000-8000-000000000102"
REVOKED_ID = "00000000-0000-4000-8000-000000000103"
EXPIRED_ID = "00000000-0000-4000-8000-000000000104"
FOREIGN_CHILD_ID = "00000000-0000-4000-8000-000000000105"
REQUEST_A = "10000000-0000-4000-8000-000000000001"
REQUEST_B = "10000000-0000-4000-8000-000000000002"


@pytest.fixture
def client(tmp_path, monkeypatch):
    url = "sqlite:///" + str(tmp_path / "quarantine-assets.db")
    monkeypatch.setenv("ASSET_DATABASE_URL", url)
    monkeypatch.setenv("ASSET_SERVICE_TOKEN", TOKEN)
    main._sessions.cache_clear()
    main._engine.cache_clear()
    main.Base.metadata.create_all(bind=main._engine(url))
    main.app.state.asset_test_database_url = url
    with TestClient(main.app) as test_client:
        yield test_client
    main._sessions.cache_clear()
    main._engine.cache_clear()


def headers():
    return {"Authorization": "Bearer " + TOKEN}


def add_asset(
    url: str,
    asset_id: str,
    *,
    status: str = "active",
    source_asset_id: str | None = None,
    asset_role: str = "source",
    publication_state: str = "private_only",
    revoked: bool = False,
    retention_until=None,
    owner_user_id: str = "subject-001",
):
    now = datetime.now(timezone.utc)
    with main._sessions(url)() as db:
        db.add(main.AssetRow(
            asset_id=asset_id,
            owner_user_id=owner_user_id,
            purpose="appearance_source_image" if asset_role == "source" else "appearance_render_output",
            parent_id="look-root" if asset_id == ROOT_ID else "look-child",
            object_key="private/test/" + asset_id + ".png",
            content_type="image/png",
            byte_size=128,
            sha256="a" * 64,
            status=status,
            asset_role=asset_role,
            source_asset_id=source_asset_id,
            source_sha256=("a" * 64) if source_asset_id else None,
            publication_scope="approved_public" if publication_state == "approved" else "private_only",
            publication_state="revoked" if revoked else publication_state,
            publication_surface="shared_link" if publication_state == "approved" else None,
            consent_receipt_id="consent-test-001" if publication_state == "approved" else None,
            consent_version="click-it-v1" if publication_state == "approved" else None,
            masking_attestation_id="masking-test-001" if publication_state == "approved" else None,
            masking_model_sha256="b" * 64 if publication_state == "approved" else None,
            human_privacy_review_receipt_id="review-test-001" if publication_state == "approved" else None,
            human_privacy_reviewer_ref="reviewer-001" if publication_state == "approved" else None,
            human_privacy_reviewed_at=now if publication_state == "approved" else None,
            revoked_at=now if revoked else None,
            retention_until=retention_until,
            created_at=now,
        ))
        db.commit()


def quarantine(client, asset_id: str, request_id: str = REQUEST_A, reason: str = "nonconsensual"):
    return client.post(
        f"/internal/v1/assets/{asset_id}/quarantine",
        headers=headers(),
        json={"request_id": request_id, "reason_code": reason, "unpublish_required": True},
    )


def unquarantine(client, asset_id: str, request_id: str = REQUEST_A):
    return client.post(
        f"/internal/v1/assets/{asset_id}/unquarantine",
        headers=headers(),
        json={"request_id": request_id, "resolution_code": "rights_review_rejected"},
    )


def status(client, asset_id: str):
    with main._sessions(client.app.state.asset_test_database_url)() as db:
        return db.get(main.AssetRow, asset_id)


def test_quarantine_requires_internal_authentication(client):
    response = client.post(
        f"/internal/v1/assets/{ROOT_ID}/quarantine",
        json={"request_id": REQUEST_A, "reason_code": "nonconsensual", "unpublish_required": True},
    )
    assert response.status_code == 401


def test_quarantine_blocks_origin_and_derivatives_then_releases_only_to_review(client):
    url = client.app.state.asset_test_database_url
    add_asset(url, ROOT_ID, publication_state="approved")
    add_asset(url, CHILD_ID, source_asset_id=ROOT_ID, asset_role="derivative")

    response = quarantine(client, ROOT_ID)
    assert response.status_code == 200
    assert response.json()["quarantined"] is True
    assert response.json()["unpublished"] is True
    assert response.json()["origin_unpublished"] is True
    assert response.json()["external_propagation_complete"] is False
    assert status(client, ROOT_ID).status == "quarantined"
    assert status(client, CHILD_ID).status == "quarantined"
    assert status(client, ROOT_ID).publication_state == "pending_review"

    content = client.get(
        f"/internal/v1/assets/{ROOT_ID}/content",
        headers=headers(),
        params={"subject_id": "subject-001", "purpose": "appearance_source_image", "parent_id": "look-root"},
    )
    assert content.status_code == 404

    released = unquarantine(client, ROOT_ID)
    assert released.status_code == 200
    assert released.json()["unquarantined"] is True
    assert status(client, ROOT_ID).status == "active"
    assert status(client, CHILD_ID).status == "active"
    assert status(client, ROOT_ID).publication_state == "pending_review"


def test_multiple_rights_cases_hold_asset_until_every_request_is_released(client):
    add_asset(client.app.state.asset_test_database_url, ROOT_ID)
    assert quarantine(client, ROOT_ID, REQUEST_A).status_code == 200
    assert quarantine(client, ROOT_ID, REQUEST_B, "possible_minor").status_code == 200

    first_release = unquarantine(client, ROOT_ID, REQUEST_A)
    assert first_release.status_code == 200
    assert first_release.json()["still_quarantined"] is True
    assert status(client, ROOT_ID).status == "quarantined"

    second_release = unquarantine(client, ROOT_ID, REQUEST_B)
    assert second_release.status_code == 200
    assert second_release.json()["still_quarantined"] is False
    assert status(client, ROOT_ID).status == "active"

    # A retry after a committed release is idempotent and does not reopen a hold.
    assert unquarantine(client, ROOT_ID, REQUEST_B).status_code == 200
    assert status(client, ROOT_ID).status == "active"
    assert quarantine(client, ROOT_ID, REQUEST_B, "possible_minor").status_code == 409


def test_unquarantine_never_reverses_permanent_consent_revocation(client):
    add_asset(client.app.state.asset_test_database_url, REVOKED_ID, revoked=True)
    assert quarantine(client, REVOKED_ID).status_code == 200
    response = unquarantine(client, REVOKED_ID)
    assert response.status_code == 200
    assert response.json()["unquarantined"] is True
    assert response.json()["asset_available"] is False
    assert status(client, REVOKED_ID).status == "quarantined"
    assert status(client, REVOKED_ID).publication_state == "revoked"


def test_quarantine_is_idempotent_but_request_reason_cannot_be_rewritten(client):
    add_asset(client.app.state.asset_test_database_url, ROOT_ID)
    assert quarantine(client, ROOT_ID, REQUEST_A, "nonconsensual").status_code == 200
    assert quarantine(client, ROOT_ID, REQUEST_A, "nonconsensual").status_code == 200
    conflict = quarantine(client, ROOT_ID, REQUEST_A, "possible_minor")
    assert conflict.status_code == 409


def test_unquarantine_requires_a_real_hold_and_quarantine_cannot_restore_deleted_assets(client):
    add_asset(client.app.state.asset_test_database_url, ROOT_ID, status="deleted")
    assert quarantine(client, ROOT_ID).status_code == 409
    assert unquarantine(client, ROOT_ID).status_code == 404


def test_expired_quarantined_assets_remain_eligible_for_physical_purge(client):
    expired = datetime.now(timezone.utc) - timedelta(seconds=1)
    add_asset(
        client.app.state.asset_test_database_url,
        EXPIRED_ID,
        status="quarantined",
        retention_until=expired,
    )
    with main._sessions(client.app.state.asset_test_database_url)() as db:
        candidates = list(db.scalars(main._pending_asset_purge_query(datetime.now(timezone.utc))).all())
    assert EXPIRED_ID in {row.asset_id for row in candidates}



def test_quarantine_never_cascades_across_tenant_boundaries(client):
    url = client.app.state.asset_test_database_url
    add_asset(url, ROOT_ID)
    add_asset(
        url,
        FOREIGN_CHILD_ID,
        source_asset_id=ROOT_ID,
        asset_role="derivative",
        owner_user_id="subject-002",
    )

    assert quarantine(client, ROOT_ID).status_code == 200
    assert status(client, ROOT_ID).status == "quarantined"
    assert status(client, FOREIGN_CHILD_ID).status == "active"


def test_unquarantine_does_not_restore_expired_asset(client):
    expired = datetime.now(timezone.utc) - timedelta(seconds=1)
    add_asset(
        client.app.state.asset_test_database_url,
        EXPIRED_ID,
        retention_until=expired,
    )
    assert quarantine(client, EXPIRED_ID).status_code == 200
    response = unquarantine(client, EXPIRED_ID)
    assert response.status_code == 200
    assert response.json()["asset_available"] is False
    assert status(client, EXPIRED_ID).status == "quarantined"
