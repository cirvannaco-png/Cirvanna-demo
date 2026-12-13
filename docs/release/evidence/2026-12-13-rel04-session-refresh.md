# REL-04 execution refresh — 2026-12-13

**Schedule owner:** Authentication/identity and server-authoritative authorization  
**Gate:** REL-04 — Real OIDC identity and browser session lifecycle  
**State:** IN_PROGRESS; no acceptance criteria changed or waived  
**Observed:** 2026-12-13 13:38 Africa/Nairobi (2026-12-13T10:38:00Z)  
**Canonical main at start of session:** `e15ad0717b1ac6635f0e249753f4025f9d0142f0`  
**Implementation PR:** [#461](https://github.com/cirvannaco-png/Cirvanna-demo/pull/461)  
**Implementation head at verification:** `9f1526bdafcbfe75d962807487d71e3be1c0dfd8`

## Verified repository and CI evidence

- PR branch `fix/rel04-verified-postgres-tls-2026-12-10` compares 7 commits ahead and 0 behind `main`; four paths changed at the verified implementation head.
- Exact-head GitHub Actions all completed successfully: Architecture validation, Appearance look-session checks, Marketplace BFF checks, Privacy Governance, and Container image builds (5/5).
- Combined commit-status endpoint returned no individual status records. Workflow-run records above are the evidence for the 5/5 result.
- No independent GitHub review submission or inline review thread exists. The execution-agent hostile review is not independent approval.
- Branch inventory was paginated to completion: 457 remote branches. The connected GitHub action set did not expose a complete pull-request listing operation; no total PR count is asserted in this record.

## Verified staging/provider preflight

- Supabase staging project `opmfudcofezmatqqsfho` is `ACTIVE_HEALTHY`, Frankfurt (`eu-central-1`), PostgreSQL 17.12.
- Read-only catalog query confirms `cirvanna_bff_auth` and `cirvanna_bff_auth_app` are both `NOLOGIN`; `cirvanna_bff_auth_app` is a member of `cirvanna_bff_auth`. No runtime LOGIN principal was created.
- Staging migration inventory includes `bff_0001_auth_private_sessions` (version `20261125170001`) and the existing identity/Twin migrations.
- Supabase OAuth provider activation and callback registration remain unverified; the connected management actions do not expose that Auth provider configuration.
- Render workspace discovery returned multiple workspaces across two linked accounts. No workspace was selected for service inspection, and no BFF service, environment variable, secret, or deployment was created.
- No database writes, role creation, secret changes, provider changes, deployment, paid provisioning, production mutation, branch deletion, or force-push occurred.

## Current acceptance blockers

1. Independent security approval of the exact guarded staging LOGIN provisioning procedure.
2. Authorized operator provisions the dedicated staging BFF LOGIN through the protected secret channel; no password may be placed in chat, SQL, Git, shell history, or CI.
3. Verify a real OAuth provider and approved callback URLs.
4. Confirm a zero-charge runtime target and secure secret binding.
5. Execute provider-issued browser login, refresh, logout, expiry, signing-key rotation, wrong issuer/audience, subject mismatch, and role-isolation tests against the deployed staging BFF.
6. Obtain independent security review and rerun required CI on the final PR head.

## Gate decision and next action

REL-04 remains `IN_PROGRESS`; `verified_commit` remains null. Do not merge this PR or claim release acceptance from code and CI alone. Next action: obtain independent security approval for the guarded staging identity procedure, then perform the approved staging identity/provider/runtime transaction and real browser E2E suite.