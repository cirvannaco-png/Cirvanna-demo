# REL-04 verified database TLS hardening — 2026-12-10

**Gate:** REL-04 — Real OIDC identity and browser session lifecycle  
**Schedule owner:** Authentication/identity and server-authoritative authorization workstream  
**Status:** IN_PROGRESS; this is partial code-level evidence, not gate acceptance.  
**Canonical main at branch start:** `e15ad0717b1ac6635f0e249753f4025f9d0142f0`  
**Implementation PR:** [#461](https://github.com/cirvannaco-png/Cirvanna-demo/pull/461)  
**Branch:** `fix/rel04-verified-postgres-tls-2026-12-10`

## Finding and change

The Marketplace BFF auth-session pool used asyncpg `ssl="require"`. The asyncpg API documents that this mode requires encryption but ignores certificate-verification errors. Its `ssl=True` mode uses a default SSL context with certificate and hostname verification.

The pool now uses `ssl=True`. A regression test verifies that `_db()` passes this setting to `asyncpg.create_pool` while preserving the existing 1–5 connection bound and five-second command timeout. No auth schema, role, cookie, token, session, migration, retry, or authorization behavior was changed.

## Code review and hosted checks

- The diff is limited to `services/marketplace-bff/app/auth_sessions.py` and `services/marketplace-bff/tests/test_auth_sessions.py`.
- The first exact-head architecture run correctly rejected a password-like string in the dummy test DSN. The fixture was changed to a password-free DSN; the repository secret scanner was not weakened.
- On corrected code head `71e284aa0fc19d0d51000ca839c6db0699f3e350`, Marketplace BFF checks passed, Architecture validation passed, Privacy Governance passed, and Appearance checks passed.
- Container image build was still running at the time of this record. The current PR head and all checks must be revalidated before promotion.
- Local tests were not run because the execution environment could not resolve GitHub DNS. No local pass is claimed.
- No independent human security approval is recorded. The requested Codex security review returned a usage-limit response, not a review.

## Live staging preflight (read-only)

Supabase project `opmfudcofezmatqqsfho` is `ACTIVE_HEALTHY` in `eu-central-1`, PostgreSQL 17.12, with 23 applied migrations.

Read-only role-catalog and membership queries confirmed the six existing NOLOGIN group roles:
- `identity_learning_app` inherits only `identity_learning_service`.
- `twin_registry_app` inherits only `twin_registry_service`.
- `cirvanna_bff_auth_app` inherits only `cirvanna_bff_auth`.

All six have LOGIN disabled and superuser, CREATEDB, CREATEROLE, REPLICATION and BYPASSRLS disabled. The three intended runtime LOGIN principals are absent. This confirms preflight shape only; no credentials or principals were created.

The Cirvanna Render workspace has seven web services, including Catalog staging, but no Marketplace BFF service. No service was created or deployed. No environment variables or secrets were changed.

## Remaining REL-04 acceptance requirements

1. Independent security approval of the exact guarded staging provisioning procedure.
2. Authorized operator provisioning of the dedicated staging BFF LOGIN through the protected secret channel; no passwords in chat, SQL text, Git, shell history or CI.
3. Verified Supabase OAuth provider configuration and approved callback URLs.
4. A zero-charge BFF runtime target and secure secret binding.
5. Real provider-issued browser login, refresh, logout, expiry and signing-key rotation tests.
6. Negative issuer, audience, subject-mismatch and role-isolation tests against the deployed runtime.
7. Independent security review and passing exact-head CI.

**Gate decision:** REL-04 remains `in_progress`. Do not set `verified_commit`, do not mark the gate passed, and do not merge this PR solely because implementation or CI checks pass.
