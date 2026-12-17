from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app import main

TOKEN = "asset-service-rights-test-token-at-least-32-bytes"
ACTIVE_ID = "00000000-0000-4000-8000-000000000001"
DELETED_ID = "00000000-0000-4000-8000-000000000002"
EXPIRED_ID = "00000000-0000-4000-8000-000000000003"
MESH_ID = "00000000-0000-4000-8000-000000000004"
UNCLASSIFIED_ID = "00000000-0000-4000-8000-000000000005"


@pytest.fixture
def client(tmp_path, monkeypatch):
    url = "sqlite:///" + str(tmp_path / "rights-assets.db")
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


def auth():
    return {"Authorization": "Bearer " + TOKEN}


def add_asset(url: str, asset_id: str, *, status: str = "active", retention_until=None, content_type: str = "image/png", purpose: str = "appearance_source_image", asset_role: str = "source"):
    with main._sessions(url)() as db:
        db.add(main.AssetRow(
            asset_id=asset_id,
            owner_user_id="subject-001",
            purpose=purpose,
            parent_id="look-001",
            object_key="private/test/" + asset_id + ".png",
            content_type=content_type,
            byte_size=128,
            sha256="a" * 64,
            status=status,
            asset_role=asset_role,
            retention_until=retention_until,
        ))
        db.commit()


def resolve(client, asset_id: str):
    return client.post(
        "/internal/v1/assets/resolve",
        headers=auth(),
        json={"asset_reference": asset_id, "purpose": "image_rights_request"},
    )


def test_rights_reference_resolution_requires_internal_authentication(client):
    response = client.post(
        "/internal/v1/assets/resolve",
        json={"asset_reference": ACTIVE_ID, "purpose": "image_rights_request"},
    )
    assert response.status_code == 401


def test_rights_reference_resolution_returns_only_active_opaque_asset_identity(client):
    add_asset(client.app.state.asset_test_database_url, ACTIVE_ID)
    response = resolve(client, ACTIVE_ID)
    assert response.status_code == 200
    assert response.json() == {"asset_id": ACTIVE_ID, "found": True, "active": True}


def test_rights_reference_resolution_hides_tombstoned_and_expired_assets(client):
    url = client.app.state.asset_test_database_url
    add_asset(url, DELETED_ID, status="deleted")
    add_asset(url, EXPIRED_ID, retention_until=datetime.now(timezone.utc) - timedelta(seconds=1))
    assert resolve(client, DELETED_ID).status_code == 404
    assert resolve(client, EXPIRED_ID).status_code == 404


def test_rights_reference_resolution_rejects_invalid_or_unknown_references(client):
    assert resolve(client, "not-a-uuid").status_code == 422
    assert resolve(client, ACTIVE_ID).status_code == 404


def test_rights_reference_resolution_rejects_unrecognized_purpose(client):
    response = client.post(
        "/internal/v1/assets/resolve",
        headers=auth(),
        json={"asset_reference": ACTIVE_ID, "purpose": "arbitrary_lookup"},
    )
    assert response.status_code == 422


def test_rights_reference_resolution_never_resolves_twin_meshes(client):
    add_asset(
        client.app.state.asset_test_database_url,
        MESH_ID,
        content_type="model/gltf-binary",
        purpose="twin_representation",
        asset_role="representation",
    )
    assert resolve(client, MESH_ID).status_code == 404


def test_rights_reference_resolution_rejects_unclassified_legacy_assets(client):
    add_asset(
        client.app.state.asset_test_database_url,
        UNCLASSIFIED_ID,
        asset_role="unclassified",
    )
    assert resolve(client, UNCLASSIFIED_ID).status_code == 404
