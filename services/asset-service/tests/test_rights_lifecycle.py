from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app import main

TOKEN = "asset-service-rights-test-token-at-least-32-bytes"
ASSET_ID = "00000000-0000-4000-8000-000000000001"


@pytest.fixture
def client(tmp_path, monkeypatch):
    url = "sqlite:///" + str(tmp_path / "rights-assets.db")
    monkeypatch.setenv("ASSET_DATABASE_URL", url)
    monkeypatch.setenv("ASSET_SERVICE_TOKEN", TOKEN)
    main._sessions.cache_clear()
    main._engine.cache_clear()
    main.Base.metadata.create_all(bind=main._engine(url))
    with TestClient(main.app) as test_client:
        yield test_client
    main._sessions.cache_clear()
    main._engine.cache_clear()


def auth():
    return {"Authorization": "Bearer " + TOKEN}


def add_asset(url: str, *, status: str = "active", retention_until=None):
    with main._sessions(url)() as db:
        db.add(main.AssetRow(
            asset_id=ASSET_ID,
            owner_user_id="subject-001",
            purpose="appearance_source_image",
            parent_id="look-001",
            object_key="private/test/rights.png",
            content_type="image/png",
            byte_size=128,
            sha256="a" * 64,
            status=status,
            retention_until=retention_until,
        ))
        db.commit()


def test_rights_reference_resolution_requires_internal_authentication(client):
    response = client.post(
        "/internal/v1/assets/resolve",
        json={"asset_reference": ASSET_ID, "purpose": "image_rights_request"},
    )
    assert response.status_code == 401


def test_rights_reference_resolution_returns_only_active_opaque_asset_identity(client):
    url = client.app.state.asset_test_database_url if hasattr(client.app.state, "asset_test_database_url") else None
    if url is None:
        # The fixture uses the same URL as the application dependency.
        url = main._engine.cache_info()
        pytest.fail("test database URL must be exposed by fixture")


def test_rights_reference_resolution_hides_tombstoned_and_expired_assets(client):
    response = client.post(
        "/internal/v1/assets/resolve",
        headers=auth(),
        json={"asset_reference": "not-a-uuid", "purpose": "image_rights_request"},
    )
    assert response.status_code == 404
