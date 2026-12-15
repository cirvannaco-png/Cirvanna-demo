from __future__ import annotations

import os

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app import main


def test_supabase_object_policy_guard_uses_real_postgresql_catalogs():
    url = os.getenv("ASSET_TEST_POSTGRES_URL", "").strip()
    if not url:
        pytest.skip("ASSET_TEST_POSTGRES_URL is only configured by the disposable PostgreSQL CI job")
    parsed = make_url(url)
    if parsed.host not in {"localhost", "127.0.0.1", "::1"}:
        pytest.skip("refusing to mutate a non-local PostgreSQL database from this test")

    engine = create_engine(url)
    policy_name = "cirvanna_policy_guard_inherited_read_test"
    public_policy_name = "cirvanna_policy_guard_public_read_test"
    role_name = "cirvanna_policy_guard_test"
    cleanup_role = text("""
        DO $cleanup$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'cirvanna_policy_guard_test') THEN
                EXECUTE 'REVOKE cirvanna_policy_guard_test FROM authenticated';
                EXECUTE 'DROP ROLE cirvanna_policy_guard_test';
            END IF;
        END;
        $cleanup$;
    """)
    try:
        with engine.begin() as connection:
            connection.execute(text("DROP POLICY IF EXISTS cirvanna_policy_guard_inherited_read_test ON storage.objects"))
            connection.execute(text("DROP POLICY IF EXISTS cirvanna_policy_guard_public_read_test ON storage.objects"))
            connection.execute(cleanup_role)
            connection.execute(text("ALTER TABLE storage.objects ENABLE ROW LEVEL SECURITY"))

        with Session(engine) as session:
            assert main._supabase_storage_objects_are_private(session) is True

        with engine.begin() as connection:
            connection.execute(
                text(
                    f"CREATE POLICY {public_policy_name} ON storage.objects "
                    "FOR SELECT TO PUBLIC USING (true)"
                )
            )

        with Session(engine) as session:
            assert main._supabase_storage_objects_are_private(session) is False

        with engine.begin() as connection:
            connection.execute(text(f"DROP POLICY IF EXISTS {public_policy_name} ON storage.objects"))

        with engine.begin() as connection:
            connection.execute(text(f"CREATE ROLE {role_name} NOLOGIN"))
            connection.execute(text(f"GRANT {role_name} TO authenticated"))
            connection.execute(
                text(
                    f"CREATE POLICY {policy_name} ON storage.objects "
                    f"FOR SELECT TO {role_name} USING (true)"
                )
            )

        with Session(engine) as session:
            assert main._supabase_storage_objects_are_private(session) is False

        with engine.begin() as connection:
            connection.execute(text(f"DROP POLICY IF EXISTS {policy_name} ON storage.objects"))
            connection.execute(text(f"REVOKE {role_name} FROM authenticated"))
            connection.execute(text(f"DROP ROLE IF EXISTS {role_name}"))
            connection.execute(text("ALTER TABLE storage.objects DISABLE ROW LEVEL SECURITY"))

        with Session(engine) as session:
            assert main._supabase_storage_objects_are_private(session) is False

        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE storage.objects ENABLE ROW LEVEL SECURITY"))

        with Session(engine) as session:
            assert main._supabase_storage_objects_are_private(session) is True
    finally:
        with engine.begin() as connection:
            connection.execute(text(f"DROP POLICY IF EXISTS {policy_name} ON storage.objects"))
            connection.execute(text(f"DROP POLICY IF EXISTS {public_policy_name} ON storage.objects"))
            connection.execute(cleanup_role)
            connection.execute(text("ALTER TABLE storage.objects ENABLE ROW LEVEL SECURITY"))
        engine.dispose()
