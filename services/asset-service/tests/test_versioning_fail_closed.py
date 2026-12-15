from __future__ import annotations

from botocore.exceptions import ClientError
from fastapi import HTTPException
import pytest
from types import SimpleNamespace

from app import main


class _Mappings:
    def __init__(self, row):
        self.row = row

    def first(self):
        return self.row


class _Result:
    def __init__(self, row):
        self.row = row

    def mappings(self):
        return _Mappings(self.row)


class _ScalarResult:
    def __init__(self, value):
        self.value = value

    def scalar_one_or_none(self):
        return self.value


class _DB:
    def __init__(
        self, row, project_ref="cirvanna-staging",
        objects_rls=True, client_read_policies=0,
    ):
        self.row = row
        self.project_ref = project_ref
        self.objects_rls = objects_rls
        self.client_read_policies = client_read_policies
        self.queries = 0

    def get_bind(self):
        if self.project_ref is None:
            return SimpleNamespace(url=SimpleNamespace(
                host="pooler.example.invalid",
                username="asset_service_app",
            ))
        return SimpleNamespace(url=SimpleNamespace(
            host=f"db.{self.project_ref}.supabase.co",
            username=f"postgres.{self.project_ref}",
        ))

    def execute(self, statement, *_args, **_kwargs):
        self.queries += 1
        query = str(statement)
        if "storage.objects" in query and "pg_class" in query:
            return _ScalarResult(self.objects_rls)
        if "pg_policies" in query and "storage" in query:
            return _ScalarResult(self.client_read_policies)
        return _Result(self.row)


class _S3:
    def __init__(
        self, versioning_status=None, *, keep_object=False, head_error=None,
        project_ref="cirvanna-staging", endpoint_url=None,
    ):
        self.versioning_status = versioning_status
        self.meta = SimpleNamespace(
            endpoint_url=endpoint_url or f"https://{project_ref}.storage.supabase.co/storage/v1/s3"
        )
        self.keep_object = keep_object
        self.head_error = head_error
        self.delete_calls = 0
        self.head_calls = 0

    def get_bucket_versioning(self, *, Bucket):
        return {"Status": self.versioning_status} if self.versioning_status else {}

    def delete_object(self, *, Bucket, Key):
        self.delete_calls += 1
        if not self.keep_object:
            self.exists = False
        else:
            self.exists = True

    def head_object(self, *, Bucket, Key):
        self.head_calls += 1
        if self.head_error:
            raise self.head_error
        if getattr(self, "exists", False):
            return {"ContentLength": 10}
        raise ClientError(
            {"Error": {"Code": "404", "Message": "Not Found"}, "ResponseMetadata": {"HTTPStatusCode": 404}},
            "HeadObject",
        )


def _supabase_bucket(
    *, public=False, versioning="DISABLED", rls=True,
    project_ref="cirvanna-staging", objects_rls=True, client_read_policies=0,
):
    return _DB(
        {"public": public, "versioning_status": versioning, "relrowsecurity": rls},
        project_ref=project_ref,
        objects_rls=objects_rls,
        client_read_policies=client_read_policies,
    )


def test_supabase_disabled_versioning_is_required_before_storage_mutation(monkeypatch):
    monkeypatch.setenv("ASSET_STORAGE_PROVIDER", "supabase")
    db = _supabase_bucket()
    client = _S3()
    main._ensure_bucket_versioning_disabled(db, client, "cirvanna-private-assets")
    assert db.queries == 3
    assert client.delete_calls == 0


@pytest.mark.parametrize("status", ["ENABLED", "SUSPENDED", "", None])
def test_supabase_enabled_suspended_or_unknown_versioning_fails_closed(monkeypatch, status):
    monkeypatch.setenv("ASSET_STORAGE_PROVIDER", "supabase")
    db = _supabase_bucket(versioning=status)
    with pytest.raises(HTTPException) as error:
        main._ensure_bucket_versioning_disabled(db, _S3(), "cirvanna-private-assets")
    assert error.value.status_code == 503
    assert error.value.detail["code"] == "ASSET_BUCKET_VERSIONING_UNSAFE"


def test_supabase_public_or_missing_bucket_fails_closed(monkeypatch):
    monkeypatch.setenv("ASSET_STORAGE_PROVIDER", "supabase")
    for db in (_supabase_bucket(public=True), _DB(None)):
        with pytest.raises(HTTPException) as error:
            main._ensure_bucket_versioning_disabled(db, _S3(), "cirvanna-private-assets")
        assert error.value.status_code == 503


def test_s3_enabled_or_suspended_versioning_fails_closed(monkeypatch):
    monkeypatch.setenv("ASSET_STORAGE_PROVIDER", "s3")
    for status in ("Enabled", "Suspended"):
        with pytest.raises(HTTPException) as error:
            main._ensure_bucket_versioning_disabled(_DB(None), _S3(status), "cirvanna-private-assets")
        assert error.value.status_code == 503


def test_s3_unconfigured_versioning_is_accepted(monkeypatch):
    monkeypatch.setenv("ASSET_STORAGE_PROVIDER", "s3")
    main._ensure_bucket_versioning_disabled(_DB(None), _S3(None), "cirvanna-private-assets")


def test_delete_is_not_attempted_when_bucket_versioning_is_enabled(monkeypatch):
    monkeypatch.setenv("ASSET_STORAGE_PROVIDER", "supabase")
    client = _S3()
    with pytest.raises(HTTPException):
        main._delete_object_and_verify(client, "cirvanna-private-assets", "private/a.png", _supabase_bucket(versioning="ENABLED"))
    assert client.delete_calls == 0
    assert client.head_calls == 0


def test_delete_requires_head_absence_after_versioning_check(monkeypatch):
    monkeypatch.setenv("ASSET_STORAGE_PROVIDER", "supabase")
    client = _S3()
    main._delete_object_and_verify(client, "cirvanna-private-assets", "private/a.png", _supabase_bucket())
    assert client.delete_calls == 1
    assert client.head_calls == 1


def test_delete_does_not_accept_ambiguous_404_as_proof_of_absence(monkeypatch):
    monkeypatch.setenv("ASSET_STORAGE_PROVIDER", "supabase")
    client = _S3(head_error=ClientError(
        {"Error": {"Code": "AccessDenied", "Message": "masked"}, "ResponseMetadata": {"HTTPStatusCode": 404}},
        "HeadObject",
    ))
    with pytest.raises(ClientError):
        main._delete_object_and_verify(client, "cirvanna-private-assets", "private/a.png", _supabase_bucket())



def test_supabase_bucket_metadata_rls_must_remain_enabled(monkeypatch):
    monkeypatch.setenv("ASSET_STORAGE_PROVIDER", "supabase")
    with pytest.raises(HTTPException) as error:
        main._ensure_bucket_versioning_disabled(
            _supabase_bucket(rls=False),
            _S3(),
            "cirvanna-private-assets",
        )
    assert error.value.status_code == 503
    assert error.value.detail["code"] == "ASSET_BUCKET_VERSIONING_UNSAFE"



def test_supabase_canonical_project_endpoint_is_accepted(monkeypatch):
    monkeypatch.setenv("ASSET_STORAGE_PROVIDER", "supabase")
    db = _supabase_bucket()
    client = _S3(endpoint_url="https://cirvanna-staging.supabase.co/storage/v1/s3")

    main._ensure_bucket_versioning_disabled(db, client, "cirvanna-private-assets")

    assert db.queries == 3
    assert client.delete_calls == 0
    assert client.head_calls == 0


def test_supabase_storage_project_mismatch_fails_closed_before_delete(monkeypatch):
    monkeypatch.setenv("ASSET_STORAGE_PROVIDER", "supabase")
    db = _supabase_bucket(project_ref="database-project")
    client = _S3(project_ref="storage-project")

    with pytest.raises(HTTPException) as error:
        main._delete_object_and_verify(
            client, "cirvanna-private-assets", "private/a.png", db
        )

    assert error.value.status_code == 503
    assert error.value.detail["code"] == "ASSET_STORAGE_PROJECT_MISMATCH"
    assert db.queries == 0
    assert client.delete_calls == 0
    assert client.head_calls == 0


@pytest.mark.parametrize(
    "endpoint_url",
    [
        "http://cirvanna-staging.storage.supabase.co/storage/v1/s3",
        "https://user:not_a_secret@cirvanna-staging.storage.supabase.co/storage/v1/s3",
        "https://cirvanna-staging.storage.supabase.co:444/storage/v1/s3",
    ],
)
def test_supabase_readiness_rejects_unsafe_endpoint_before_database_access(monkeypatch, endpoint_url):
    monkeypatch.setenv("ASSET_STORAGE_PROVIDER", "supabase")
    db = _supabase_bucket()
    client = _S3(endpoint_url=endpoint_url)

    assert main._verify_private_bucket(client, "cirvanna-private-assets", db) is False
    assert db.queries == 0


@pytest.mark.parametrize(
    "endpoint_url",
    [
        "http://cirvanna-staging.storage.supabase.co/storage/v1/s3",
        "https://user:not_a_secret@cirvanna-staging.storage.supabase.co/storage/v1/s3",
        "https://cirvanna-staging.storage.supabase.co:444/storage/v1/s3",
        "https://cirvanna-staging.storage.supabase.co/storage/v1/s3?redirect=1",
        "https://cirvanna-staging.storage.supabase.co/storage/v1/s3#fragment",
        "https://cirvanna-staging.supabase.co.attacker.invalid/storage/v1/s3",
    ],
)
def test_supabase_endpoint_requires_clean_https_origin_before_database_or_object_io(monkeypatch, endpoint_url):
    monkeypatch.setenv("ASSET_STORAGE_PROVIDER", "supabase")
    db = _supabase_bucket()
    client = _S3(endpoint_url=endpoint_url)

    with pytest.raises(HTTPException) as error:
        main._delete_object_and_verify(
            client, "cirvanna-private-assets", "private/a.png", db
        )

    assert error.value.status_code == 503
    assert error.value.detail["code"] == "ASSET_STORAGE_PROJECT_IDENTITY_UNVERIFIED"
    assert db.queries == 0
    assert client.delete_calls == 0
    assert client.head_calls == 0


def test_supabase_storage_project_identity_must_be_verifiable(monkeypatch):
    monkeypatch.setenv("ASSET_STORAGE_PROVIDER", "supabase")
    db = _DB(
        {"public": False, "versioning_status": "DISABLED", "relrowsecurity": True},
        project_ref=None,
    )
    client = _S3(project_ref="cirvanna-staging")

    with pytest.raises(HTTPException) as error:
        main._ensure_bucket_versioning_disabled(db, client, "cirvanna-private-assets")

    assert error.value.status_code == 503
    assert error.value.detail["code"] == "ASSET_STORAGE_PROJECT_IDENTITY_UNVERIFIED"


@pytest.mark.parametrize(
    "endpoint_url",
    [
        "https://cirvanna-staging.supabase.co/storage/v1/s3",
        "https://cirvanna-staging.storage.supabase.co/storage/v1/s3",
    ],
)
def test_supabase_storage_config_accepts_documented_project_endpoints(monkeypatch, endpoint_url):
    monkeypatch.setenv("ASSET_STORAGE_PROVIDER", "supabase")
    monkeypatch.setenv("ASSET_S3_BUCKET", "cirvanna-private-assets")
    monkeypatch.setenv("ASSET_S3_ACCESS_KEY_ID", "staging-access-key")
    monkeypatch.setenv("ASSET_S3_SECRET_ACCESS_KEY", "staging-secret-key-at-least-16")
    monkeypatch.setenv("ASSET_S3_REGION", "eu-central-1")
    monkeypatch.setenv("ASSET_S3_ENDPOINT_URL", endpoint_url)

    bucket, access, secret, endpoint = main._storage_config()

    assert bucket == "cirvanna-private-assets"
    assert access == "staging-access-key"
    assert secret == "staging-secret-key-at-least-16"
    assert endpoint == endpoint_url


@pytest.mark.parametrize(
    "endpoint_url",
    [
        "https://attacker.invalid/storage/v1/s3",
        "https://nested.project.supabase.co/storage/v1/s3",
        "https://cirvanna-staging.supabase.co/other/path",
    ],
)
def test_supabase_storage_config_rejects_non_project_or_wrong_path_endpoints(monkeypatch, endpoint_url):
    monkeypatch.setenv("ASSET_STORAGE_PROVIDER", "supabase")
    monkeypatch.setenv("ASSET_S3_BUCKET", "cirvanna-private-assets")
    monkeypatch.setenv("ASSET_S3_ACCESS_KEY_ID", "staging-access-key")
    monkeypatch.setenv("ASSET_S3_SECRET_ACCESS_KEY", "staging-secret-key-at-least-16")
    monkeypatch.setenv("ASSET_S3_REGION", "eu-central-1")
    monkeypatch.setenv("ASSET_S3_ENDPOINT_URL", endpoint_url)

    with pytest.raises(HTTPException) as error:
        main._storage_config()

    assert error.value.status_code == 503
    assert error.value.detail["code"] == "ASSET_SUPABASE_ENDPOINT_INVALID"


def test_supabase_read_rejects_cross_project_storage_before_object_read(monkeypatch):
    monkeypatch.setenv("ASSET_STORAGE_PROVIDER", "supabase")
    db = _supabase_bucket(project_ref="database-project")
    client = _S3(project_ref="storage-project")
    client.get_calls = 0

    def get_object(*, Bucket, Key):
        client.get_calls += 1
        return {"Body": SimpleNamespace(read=lambda _size: b"unexpected")}

    client.get_object = get_object
    monkeypatch.setattr(
        main,
        "_owned_asset",
        lambda *_args: SimpleNamespace(
            object_key="private/a.png",
            purpose="twin_source_image",
            sha256="0" * 64,
            content_type="image/png",
        ),
    )
    monkeypatch.setattr(main, "_object_store", lambda: (client, "cirvanna-private-assets"))

    with pytest.raises(HTTPException) as error:
        main.read_asset_content(
            "asset-0001", "subject-001", "twin_source_image", "twin-001", db
        )

    assert error.value.status_code == 503
    assert error.value.detail["code"] == "ASSET_STORAGE_PROJECT_MISMATCH"
    assert client.get_calls == 0

def test_supabase_project_binding_rejects_project_qualified_username_on_untrusted_database_host(monkeypatch):
    monkeypatch.setenv("ASSET_STORAGE_PROVIDER", "supabase")
    project_ref = "opmfudcofezmatqqsfho"
    db = _supabase_bucket(project_ref=project_ref)
    db.get_bind = lambda: SimpleNamespace(
        url=SimpleNamespace(
            host="attacker.invalid",
            username=f"postgres.{project_ref}",
            port=5432,
        )
    )
    client = _S3(project_ref=project_ref)

    with pytest.raises(HTTPException) as error:
        main._ensure_bucket_versioning_disabled(db, client, "cirvanna-private-assets")

    assert error.value.status_code == 503
    assert error.value.detail["code"] == "ASSET_STORAGE_PROJECT_IDENTITY_UNVERIFIED"
    assert db.queries == 0
    assert client.delete_calls == 0
    assert client.head_calls == 0


def test_supabase_shared_pooler_accepts_project_qualified_service_role(monkeypatch):
    monkeypatch.setenv("ASSET_STORAGE_PROVIDER", "supabase")
    project_ref = "opmfudcofezmatqqsfho"
    db = _supabase_bucket(project_ref=project_ref)
    db.get_bind = lambda: SimpleNamespace(
        url=SimpleNamespace(
            host="aws-1-eu-central-1.pooler.supabase.com",
            username=f"asset_service_app.{project_ref}",
            port=5432,
        )
    )
    client = _S3(project_ref=project_ref)

    main._ensure_bucket_versioning_disabled(db, client, "cirvanna-private-assets")

    assert db.queries == 3
    assert client.delete_calls == 0
    assert client.head_calls == 0

@pytest.mark.parametrize(
    ("objects_rls", "client_read_policies", "expected_queries"),
    [(False, 0, 2), (True, 1, 3)],
)
def test_supabase_delete_fails_closed_when_object_catalog_is_client_readable(
    monkeypatch, objects_rls, client_read_policies, expected_queries
):
    monkeypatch.setenv("ASSET_STORAGE_PROVIDER", "supabase")
    db = _supabase_bucket(
        objects_rls=objects_rls,
        client_read_policies=client_read_policies,
    )
    client = _S3()

    with pytest.raises(HTTPException) as error:
        main._delete_object_and_verify(
            client, "cirvanna-private-assets", "private/a.png", db
        )

    assert error.value.status_code == 503
    assert error.value.detail["code"] == "ASSET_STORAGE_OBJECTS_POLICY_UNSAFE"
    assert db.queries == expected_queries
    assert client.delete_calls == 0
    assert client.head_calls == 0

@pytest.mark.parametrize(
    ("objects_rls", "client_read_policies"),
    [(False, 0), (True, 1)],
)
def test_supabase_authenticated_read_fails_closed_when_object_catalog_is_unsafe(
    monkeypatch, objects_rls, client_read_policies
):
    monkeypatch.setenv("ASSET_STORAGE_PROVIDER", "supabase")
    db = _supabase_bucket(
        objects_rls=objects_rls,
        client_read_policies=client_read_policies,
    )
    client = _S3()
    client.get_calls = 0

    def get_object(*, Bucket, Key):
        client.get_calls += 1
        return {"Body": SimpleNamespace(read=lambda _size: b"unexpected")}

    client.get_object = get_object
    monkeypatch.setattr(
        main,
        "_owned_asset",
        lambda *_args: SimpleNamespace(
            object_key="private/a.png",
            purpose="twin_source_image",
            sha256="0" * 64,
            content_type="image/png",
        ),
    )
    monkeypatch.setattr(main, "_object_store", lambda: (client, "cirvanna-private-assets"))

    with pytest.raises(HTTPException) as error:
        main.read_asset_content(
            "asset-0001", "subject-001", "twin_source_image", "twin-001", db
        )

    assert error.value.status_code == 503
    assert error.value.detail["code"] == "ASSET_BUCKET_PRIVACY_UNVERIFIED"
    assert client.get_calls == 0

