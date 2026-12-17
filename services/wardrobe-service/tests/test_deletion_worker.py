import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "packages"))

from app import deletion_worker


class FakeQueue:
    def __init__(self, _engine):
        self.job = SimpleNamespace(
            asset_id="9e7a22a4-2f3b-4fb7-86a2-4a0e83dcf26d",
            owner_user_id="user-001",
            item_id="wardrobe-item-001",
            command_id="wardrobe-delete-command-001",
        )
        self.completed = False
        self.retry_code = None

    def heartbeat(self, _worker_id):
        pass

    def claim(self, *, worker_id):
        return self.job

    def complete(self, _job):
        self.completed = True
        return True

    def retry(self, _job, *, error_code):
        self.retry_code = error_code
        return "retry_scheduled"


class FakeResponse:
    def __init__(self, status_code=204):
        self.status_code = status_code


class FakeHttpClient:
    def __init__(self, status_code=204):
        self.calls = []
        self.status_code = status_code

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def delete(self, url, *, headers):
        self.calls.append((url, headers))
        return FakeResponse(self.status_code)


def test_worker_binds_asset_delete_to_wardrobe_item_purpose_and_parent(monkeypatch):
    monkeypatch.setenv("WARDROBE_DATABASE_URL", "postgresql+psycopg://localhost/wardrobe")
    monkeypatch.setenv("WARDROBE_ASSET_SERVICE_URL", "https://asset-service.example.test")
    monkeypatch.setenv("WARDROBE_ASSET_SERVICE_TOKEN", "wardrobe-test-token-that-is-long-enough")
    monkeypatch.setattr(deletion_worker, "engine_for_url", lambda _url: object())
    queue = FakeQueue(None)
    monkeypatch.setattr(deletion_worker, "WardrobeDeletionQueue", lambda _engine: queue)
    client = FakeHttpClient()

    result = deletion_worker.process_once(http_client_factory=lambda **_kwargs: client)

    assert result == "completed"
    assert queue.completed is True
    assert len(client.calls) == 1
    url, headers = client.calls[0]
    assert url == "https://asset-service.example.test/v1/assets/9e7a22a4-2f3b-4fb7-86a2-4a0e83dcf26d"
    assert headers["X-Asset-Owner-ID"] == "user-001"
    assert headers["X-Asset-Expected-Purpose"] == "wardrobe_garment_flat_lay"
    assert headers["X-Asset-Expected-Parent-ID"] == "wardrobe-item-001"


def test_worker_does_not_treat_scope_mismatch_404_as_completed(monkeypatch):
    monkeypatch.setenv("WARDROBE_DATABASE_URL", "postgresql+psycopg://localhost/wardrobe")
    monkeypatch.setenv("WARDROBE_ASSET_SERVICE_URL", "https://asset-service.example.test")
    monkeypatch.setenv("WARDROBE_ASSET_SERVICE_TOKEN", "wardrobe-test-token-that-is-long-enough")
    monkeypatch.setattr(deletion_worker, "engine_for_url", lambda _url: object())
    queue = FakeQueue(None)
    monkeypatch.setattr(deletion_worker, "WardrobeDeletionQueue", lambda _engine: queue)
    client = FakeHttpClient(status_code=404)

    result = deletion_worker.process_once(http_client_factory=lambda **_kwargs: client)

    assert result == "retry_scheduled"
    assert queue.completed is False
    assert queue.retry_code == "ASSET_SERVICE_HTTP_404"


def test_worker_rejects_non_uuid_asset_ids_without_calling_asset_service(monkeypatch):
    monkeypatch.setenv("WARDROBE_DATABASE_URL", "postgresql+psycopg://localhost/wardrobe")
    monkeypatch.setenv("WARDROBE_ASSET_SERVICE_URL", "https://asset-service.example.test")
    monkeypatch.setenv("WARDROBE_ASSET_SERVICE_TOKEN", "wardrobe-test-token-that-is-long-enough")
    monkeypatch.setattr(deletion_worker, "engine_for_url", lambda _url: object())
    queue = FakeQueue(None)
    queue.job.asset_id = "asset-001"
    monkeypatch.setattr(deletion_worker, "WardrobeDeletionQueue", lambda _engine: queue)
    client = FakeHttpClient()

    result = deletion_worker.process_once(http_client_factory=lambda **_kwargs: client)

    assert result == "retry_scheduled"
    assert queue.completed is False
    assert queue.retry_code == "ASSET_ID_INVALID"
    assert client.calls == []
