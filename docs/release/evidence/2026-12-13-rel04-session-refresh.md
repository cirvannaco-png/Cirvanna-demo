# REL-04 execution refresh — refresh-token lifecycle hardening — 2026-12-13

**Schedule owner:** Authentication/identity and server-authoritative authorization  
**Gate:** REL-04 — Real OIDC identity and browser session lifecycle  
**State:** IMPLEMENTED-UNVERIFIED; canonical ledger status remains `in_progress`  
**Observed:** 2026-12-13 14:14 Africa/Nairobi (2026-12-13T11:14:28Z)  
**Canonical main:** `e15ad0717b1ac6635f0e249753f4025f9d0142f0`  
**Implementation PR:** [#461](https://github.com/cirvannaco-png/Cirvanna-demo/pull/461)  
**Exact branch head tested:** `510d9c2776a0964960ba01bb85ed2b8f2f19366b`

## Implementation

Hostile review of the existing auth refresh lifecycle identified a transaction-ordering defect: after a successful provider refresh response, local JWT validation could raise inside the DB transaction and roll back session revocation, even though the provider may already have rotated the refresh token.

The existing auth path now:
- validates session TTL and the Fernet encryption key before calling the provider, avoiding consumption of a rotating refresh token when local configuration is invalid;
- requires non-empty string access and refresh tokens in a successful provider response;
- commits session revocation for malformed successful responses, invalid rotated JWTs, invalid expiry values and subject mismatch; errors are raised after the transaction commits;
- includes parameterized regression tests for invalid JWT, malformed provider response and invalid expiry;
- retains verified PostgreSQL TLS (`ssl=True`) and rejects privileged/malformed Supabase API key classes.

The implementation remains on the focused REL-04 branch. No speculative feature or architecture change was introduced.

## Exact-head verification

At exact head `510d9c2776a0964960ba01bb85ed2b8f2f19366b`:
- Marketplace BFF checks: **PASS**; 220 tests passed, 7 warnings.
- Auth private-schema PostgreSQL 17 migration checks: RLS, grants, rollback and re-application passed.
- Python compile: passed.
- Wardrobe style-profile tests: 5 passed.
- Portal contract tests: 7 passed.
- Architecture validation: **PASS**.
- Privacy Governance Service checks: **PASS**.
- Appearance look-session checks: **PASS**.
- Container image builds: **IN PROGRESS** at observation; 8 of 26 build steps completed, Vision Intelligence image currently building.
- Local tests were not run in this execution environment. No local pass is claimed.

An earlier BFF workflow on head `af56a90abea338b03b6c76476ecb7cd4226abb72` exposed a test-fixture omission after encryption-key preflight was added. The existing subject-mismatch test now supplies a valid mocked Fernet configuration; the latest exact-head BFF run passes all 220 tests. The initial failure is not concealed.

## Repository and PR reconciliation

- Main SHA: `e15ad0717b1ac6635f0e249753f4025f9d0142f0`.
- PR #461 branch: `fix/rel04-verified-postgres-tls-2026-12-10`.
- Compare at tested head: 15 commits ahead / 0 behind; six changed paths.
- PR state: open; GitHub currently reports mergeable=true.
- Branch inventory: 457 branches, 453 unique head SHAs, four duplicate head references.
- PR inventory: 427 total; 10 open, 417 closed, 274 merged and 143 closed-unmerged.
- Snapshot: `docs/audits/branch-pr-disposition-snapshot-2026-12-13.json`. It preserves all current branch heads and PR records. Unique-commit ancestry/content reconciliation remains incomplete for pending branches and closed-unmerged PRs; those are explicitly preserved as pending. No branch deletion or force-push occurred.

## Provider and deployment preflight

- Supabase staging `opmfudcofezmatqqsfho`: ACTIVE_HEALTHY, Frankfurt (`eu-central-1`), PostgreSQL 17.12.
- Read-only catalog verification: `cirvanna_bff_auth` and `cirvanna_bff_auth_app` remain NOLOGIN; the app role is a member of the auth group. No dedicated runtime LOGIN was created.
- Current staging migration inventory includes the existing identity, Twin, BFF session and asset lifecycle migrations.
- Supabase management tools expose project/database operations and documentation search, but not the required Auth OAuth provider configuration read/write operation. Provider activation and approved callback registration remain UNVERIFIED.
- The Cirvanna Render workspace contains the free Frankfurt Catalog staging service, but no Marketplace BFF service. No BFF service, environment variable, secret, deployment or resource was created.
- No database writes, role creation, secret changes, provider changes, paid provisioning, production mutation or live payment occurred. No cost incurred.

## Review and gate decision

- No independent GitHub review submission or inline review thread is recorded. The execution-agent hostile review is not independent approval.
- REL-04 remains `in_progress`; `verified_commit` remains null.
- No gate moved. Newly accepted gates this session: **0**.
- The fixed 23-gate denominator and the previously accepted remaining-work baseline are unchanged; no completion percentage is invented.

## Remaining acceptance blockers

1. Independent security approval of the exact guarded staging LOGIN provisioning procedure.
2. Authorized operator provisioning of the dedicated staging BFF LOGIN through the protected secret channel; credentials must not be placed in chat, SQL, Git, shell history or CI.
3. Real OAuth provider configuration and approved callback URLs.
4. Confirmed zero-charge BFF runtime and protected secret binding.
5. Provider-issued browser login, refresh, logout, expiry, signing-key rotation, wrong issuer/audience, subject mismatch and role-isolation tests against the deployed BFF.
6. Independent security review and successful exact-head CI, including the container image matrix.

**Next action:** Obtain independent security approval for the guarded staging identity procedure, then perform the approved staging identity/provider/runtime transaction and provider-backed browser E2E suite. Do not merge or claim production acceptance before all evidence exists.
