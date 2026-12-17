import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "packages"))

from app import deletion_worker


class FakeQueue:
    job = SimpleNamespace(
        asset_id="asset-001",
        owner_user_id="user-001",
        item_id="wardrobe-item-001",
        command_id="wardrobe-delete-command-001",
    )

    def __init__(self, _engine):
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
    status_code = 204


class FakeHttpClient:
    def __init__(self):
        self.calls = []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def delete(self, url, *, headers):
        self.calls.append((url, headers))
        return FakeResponse()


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
    assert url == "https://asset-service.example.test/v1/assets/asset-001"
    assert headers["X-Asset-Owner-ID"] == "user-001"
    assert headers["X-Asset-Expected-Purpose"] == "wardrobe_garment_flat_lay"
    assert headers["X-Asset-Expected-Parent-ID"] == "wardrobe-item-001"
