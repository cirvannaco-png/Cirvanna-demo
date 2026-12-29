from __future__ import annotations

import asyncio
import os

import pytest

from app import auth_sessions


def _use_loopback_postgres_without_tls_for_this_contract_test(monkeypatch) -> None:
    """Use the isolated CI database over loopback; production TLS is asserted separately."""
    real_create_pool = auth_sessions.asyncpg.create_pool

    async def create_pool(**kwargs):
        assert kwargs.get("ssl") is True
        kwargs["ssl"] = False
        return await real_create_pool(**kwargs)

    monkeypatch.setattr(auth_sessions.asyncpg, "create_pool", create_pool)


def test_runtime_principal_guard_runs_on_each_real_pool_acquisition(monkeypatch):
    runtime_dsn = os.getenv("AUTH_SESSION_DATABASE_URL")
    assert runtime_dsn, "CI must provide the isolated runtime LOGIN DSN"
    monkeypatch.setenv("AUTH_SESSION_DATABASE_URL", runtime_dsn)
    _use_loopback_postgres_without_tls_for_this_contract_test(monkeypatch)
    monkeypatch.setattr(auth_sessions, "_pool_lock", asyncio.Lock())

    setup_calls = 0
    verify = auth_sessions._verify_auth_runtime_connection

    async def counted_setup(conn):
        nonlocal setup_calls
        setup_calls += 1
        await verify(conn)

    monkeypatch.setattr(auth_sessions, "_verify_auth_runtime_connection", counted_setup)

    async def exercise():
        nonlocal setup_calls
        await auth_sessions.close_auth_pool()
        try:
            pool = await auth_sessions._db()
            # create_pool may run setup while warming its minimum-size connections.
            # Reset the counter so only the two explicit query acquisitions are counted.
            setup_calls = 0
            # Pool convenience methods acquire/release internally. The setup
            # callback must run for each acquisition, not just pool creation.
            for _ in range(2):
                role = await pool.fetchrow(
                    """
                    SELECT current_user AS principal,
                           r.rolcanlogin, r.rolsuper, r.rolcreatedb, r.rolcreaterole,
                           r.rolreplication, r.rolbypassrls, r.rolinherit,
                           (SELECT count(*) FROM pg_auth_members m WHERE m.member=r.oid) AS membership_count,
                           EXISTS (
                               SELECT 1 FROM pg_auth_members m
                               JOIN pg_roles g ON g.oid=m.roleid
                               WHERE m.member=r.oid
                                 AND g.rolname='cirvanna_bff_auth_app'
                                 AND m.inherit_option AND m.set_option AND NOT m.admin_option
                           ) AS expected_app_group
                    FROM pg_roles r WHERE r.rolname=current_user
                    """
                )
                assert role is not None
                assert role["principal"] == "cirvanna_bff_auth_login"
                assert role["rolcanlogin"] is True
                assert role["rolinherit"] is True
                assert all(not role[name] for name in (
                    "rolsuper", "rolcreatedb", "rolcreaterole", "rolreplication", "rolbypassrls"
                ))
                assert role["membership_count"] == 1
                assert role["expected_app_group"] is True
            assert setup_calls == 2
        finally:
            await auth_sessions.close_auth_pool()

    asyncio.run(exercise())


def test_runtime_principal_guard_rejects_privileged_login_on_real_pool_acquisition(monkeypatch):
    rejected_dsn = os.getenv("AUTH_SESSION_TEST_REJECTED_DATABASE_URL")
    assert rejected_dsn, "CI must provide the isolated non-runtime LOGIN DSN"
    monkeypatch.setenv("AUTH_SESSION_DATABASE_URL", rejected_dsn)
    _use_loopback_postgres_without_tls_for_this_contract_test(monkeypatch)
    monkeypatch.setattr(auth_sessions, "_pool_lock", asyncio.Lock())

    async def exercise():
        await auth_sessions.close_auth_pool()
        try:
            pool = await auth_sessions._db()
            with pytest.raises(RuntimeError, match="dedicated runtime principal"):
                await pool.fetchval("SELECT current_user")
        finally:
            await auth_sessions.close_auth_pool()

    asyncio.run(exercise())
