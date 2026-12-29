# REL-04 runtime database-principal enforcement — 26 December 2026

**Schedule owner:** Authentication / identity / server-authoritative authorization  
**Exclusive gate:** REL-04 — Real OIDC identity and browser session lifecycle  
**State:** IMPLEMENTED-UNVERIFIED; canonical ledger status remains `in_progress`  
**Canonical main:** `399ba6c32df7292fa30ed73b2e78dd2113eaa3d5`  
**Implementation PR:** [#461](https://github.com/cirvannaco-png/Cirvanna-demo/pull/461)  
**Branch:** `fix/rel04-verified-postgres-tls-2026-12-10`  
**Exact current PR head:** `83458525ad5b047a3542f53467712d980d5d846b`

## Finding

The prior implementation exposed a readiness predicate for `cirvanna_bff_auth_runtime`, and the readiness endpoint queried `current_user`. The shared `_db()` pool factory did not install a connection-acquisition guard. Consequently, a non-runtime principal could be used by normal auth-session data paths even though readiness reported the role requirement separately. Readiness is not an authorization boundary.

## Implementation

- Added `_verify_auth_runtime_connection`, which executes `SELECT current_user` and fails closed unless the principal equals the dedicated `cirvanna_bff_auth_runtime` LOGIN.
- Registered that coroutine as asyncpg's pool `setup` callback.
- asyncpg documents `setup` as running immediately before a connection is returned from `Pool.acquire()`; the callback therefore covers explicit acquisitions and pool convenience operations that acquire internally.
- Existing BFF database operations in this module use the shared `_db()` pool. The pool's existing verified TLS, min/max bounds and command timeout are preserved.
- Added regression coverage that asserts callback registration and rejects the app group role, `postgres`, and `authenticator`, while accepting only the dedicated runtime principal.

## Verification

- Source commit: `da40906b1bda1f95f21fecf29778037b791134d6`.
- Test commit and exact current PR head: `83458525ad5b047a3542f53467712d980d5d846b`.
- GitHub exact-head workflow run IDs: Marketplace BFF `51930747678`; Architecture `51930747580`; Container builds `51930747605`; Privacy Governance `51930747569`; Appearance `51930747552`.
- Architecture validation completed successfully on the exact head. The other four workflow groups were still in progress at evidence capture; their completion and results must be re-polled before promotion.
- Local test execution was not available: the execution container could not resolve `github.com` during a shallow clone. No local test pass is claimed.
- asyncpg upstream API documentation confirms the `setup` callback is invoked immediately before a connection is returned from `Pool.acquire()`: https://magicstack.github.io/asyncpg/current/api/index.html.

## Hostile review notes

- The guard runs at acquisition rather than only at pool construction or readiness, covering replacement connections and normal pool reacquisition.
- If the callback raises, asyncpg's pool implementation closes the connection rather than returning an unverified connection to the caller.
- Existing session refresh transaction ordering, refresh-token revocation, PKCE state, JWT verification, cookies, schema grants and migrations were not changed.
- The pool callback does not prove the live Supabase LOGIN exists, that provider OAuth is configured, or that the deployed service uses this pool. Those remain separate staging acceptance requirements.
- PR #461 retains a large historical branch inventory snapshot (14,510 added lines); independent review must explicitly assess this review surface.

## Remaining acceptance requirements

1. All five exact-head CI workflow groups complete successfully.
2. Independent security review of the exact head and guarded staging provisioning procedure.
3. Protected provisioning of the dedicated staging BFF LOGIN and secret binding by an authorized operator.
4. Verified real Supabase OAuth provider configuration and approved callback URLs.
5. A production-suitable BFF runtime with full zero-charge economics confirmed; no Render Free production assumption.
6. Provider-issued browser login, refresh, logout, expiry, signing-key rotation, wrong-issuer/audience and role-isolation tests against the deployed runtime.
7. Independent review approval and all required exact-head checks.

**Gate decision:** REL-04 remains `in_progress`; `verified_commit=null`. Do not merge or mark the gate passed solely because code and CI checks pass.
