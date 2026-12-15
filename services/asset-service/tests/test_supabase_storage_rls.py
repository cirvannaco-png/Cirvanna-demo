from __future__ import annotations

from types import SimpleNamespace

from app import main


class FakeSupabaseDatabase:
    def __init__(self, *, rls_enabled: bool | None, client_read_policies: int = 0):
        self.rls_enabled = rls_enabled
        self.client_read_policies = client_read_policies
        self.statements: list[str] = []

    def get_bind(self):
        return SimpleNamespace(
            url=SimpleNamespace(
                host="db.opmfudcofezmatqqsfho.supabase.co",
                username="postgres",
            )
        )

    def execute(self, statement, params=None):
        sql = str(statement)
        self.statements.append(sql)

        class Result:
            def __init__(self, value):
                self.value = value

            def scalar_one_or_none(self):
                return self.value

        class MappingResult:
            def __init__(self, row):
                self.row = row

            def mappings(self):
                return self

            def first(self):
                return self.row

        if "storage.buckets" in sql:
            assert params == {"bucket": "cirvanna-private-assets"}
            return MappingResult({
                "public": False,
                "versioning_status": "DISABLED",
                "relrowsecurity": True,
            })
        if "pg_class" in sql and "storage.objects" in sql:
            return Result(self.rls_enabled)
        if "pg_policies" in sql and "storage" in sql:
            return Result(self.client_read_policies)
        raise AssertionError(f"Unexpected SQL during readiness check: {sql}")


def test_supabase_private_bucket_rejects_storage_objects_when_rls_is_disabled(monkeypatch):
    monkeypatch.setenv("ASSET_STORAGE_PROVIDER", "supabase")
    client = SimpleNamespace(
        meta=SimpleNamespace(
            endpoint_url=(
                "https://opmfudcofezmatqqsfho.storage.supabase.co/storage/v1/s3"
            )
        )
    )
    database = FakeSupabaseDatabase(rls_enabled=False)

    assert main._verify_private_bucket(
        client, "cirvanna-private-assets", database
    ) is False
    assert any("relrowsecurity" in sql for sql in database.statements)


def test_supabase_private_bucket_requires_rls_metadata_to_be_present(monkeypatch):
    monkeypatch.setenv("ASSET_STORAGE_PROVIDER", "supabase")
    client = SimpleNamespace(
        meta=SimpleNamespace(
            endpoint_url=(
                "https://opmfudcofezmatqqsfho.storage.supabase.co/storage/v1/s3"
            )
        )
    )
    database = FakeSupabaseDatabase(rls_enabled=None)

    assert main._verify_private_bucket(
        client, "cirvanna-private-assets", database
    ) is False


def test_supabase_private_bucket_accepts_enabled_rls_without_client_read_policies(monkeypatch):
    monkeypatch.setenv("ASSET_STORAGE_PROVIDER", "supabase")
    client = SimpleNamespace(
        meta=SimpleNamespace(
            endpoint_url=(
                "https://opmfudcofezmatqqsfho.storage.supabase.co/storage/v1/s3"
            )
        )
    )
    database = FakeSupabaseDatabase(rls_enabled=True)

    assert main._verify_private_bucket(
        client, "cirvanna-private-assets", database
    ) is True
    policy_query = next(sql for sql in database.statements if "pg_policies" in sql)
    assert "pg_has_role('anon', policy_roles.role_name, 'MEMBER')" in policy_query
    assert "pg_has_role('authenticated', policy_roles.role_name, 'MEMBER')" in policy_query


def test_supabase_private_bucket_rejects_client_read_policy_drift(monkeypatch):
    monkeypatch.setenv("ASSET_STORAGE_PROVIDER", "supabase")
    client = SimpleNamespace(
        meta=SimpleNamespace(
            endpoint_url=(
                "https://opmfudcofezmatqqsfho.storage.supabase.co/storage/v1/s3"
            )
        )
    )
    database = FakeSupabaseDatabase(rls_enabled=True, client_read_policies=1)

    assert main._verify_private_bucket(
        client, "cirvanna-private-assets", database
    ) is False
