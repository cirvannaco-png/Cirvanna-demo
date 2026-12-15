# REL-04 execution evidence — current staging preflight and exact-head verification — 2026-12-15

**Schedule owner:** Authentication/identity and server-authoritative authorization  
**Exclusive gate:** REL-04 — Real OIDC identity and browser session lifecycle  
**State:** IMPLEMENTED-UNVERIFIED; canonical gate status remains `in_progress`  
**Observed:** 2026-12-15 12:22 Africa/Nairobi (2026-12-15T09:22:13Z)  
**Canonical main:** `e15ad0717b1ac6635f0e249753f4025f9d0142f0`  
**Implementation PR:** [#461](https://github.com/cirvannaco-png/Cirvanna-demo/pull/461)  
**Implementation code head verified by hosted CI:** `e8ed7f720631e4be567754f98cb203671ca897a4`  
**PR branch head after this session's evidence updates:** `f5b6b1c52b804676249f2a269a3126a4af1da80f`

## Cross-schedule ownership check

- REL-10 remains separately owned; current open PR #468 is the Neon PITR approval/policy work.
- Privacy/deletion work remains separately owned; current open work includes REL-14 PR #465 and REL-17 PRs #462/#463.
- REL-18 consent/Look It work remains separately owned in PR #467.
- No files or branches in those workstreams were changed by this session.
- REL-04 remains the exclusive gate for this schedule; no second gate was claimed.

## Repository state and reconciliation

- Main is still `e15ad0717b1ac6635f0e249753f4025f9d0142f0`; no mainline change occurred during this run.
- Fully paginated live branch inventory: **461 branches**, **457 unique branch-head SHAs** (four duplicate head references).
- Fully paginated pull-request inventory: **431 PRs** — **14 open**, **274 merged**, **143 closed-unmerged**.
- PR #461 remains open, based on main, **20 commits ahead / 0 behind**, with nine changed paths after evidence updates. The code changes remain those tested at implementation head `e8ed7f720631e4be567754f98cb203671ca897a4`.
- Its current diff includes the 14,510-line 2026-12-13 branch/PR inventory snapshot. This materially increases review surface; the snapshot is not refreshed by this run and complete per-commit disposition remains pending.
- No branch was deleted, force-pushed, rebased, closed or discarded. No PR was merged.
- PR #461 has no submitted independent review and no inline review threads.

## Exact-head CI

The five GitHub Actions workflow groups associated with PR head `e8ed7f720631e4be567754f98cb203671ca897a4` completed successfully:

- Marketplace BFF checks
- Architecture validation
- Privacy Governance Service checks
- Appearance look-session checks
- Container image builds

These are hosted exact-head results. No local test run is claimed: the execution container could not resolve `github.com` during a read-only clone attempt. No test result is inferred from that failed clone.

## Live Supabase staging checks — read-only

Project `opmfudcofezmatqqsfho`:

- Status: `ACTIVE_HEALTHY`
- Region: `eu-central-1` (Frankfurt)
- PostgreSQL: 17.12
- Applied migrations returned: 27

A read-only PostgreSQL role query confirmed:

- `cirvanna_bff_auth`: NOLOGIN, no superuser/CREATEDB/CREATEROLE/REPLICATION/BYPASSRLS.
- `cirvanna_bff_auth_app`: NOLOGIN, member of `cirvanna_bff_auth`, no elevated attributes.
- The dedicated `cirvanna_bff_auth_runtime` LOGIN role is absent.
- Identity Learning and Twin Registry application/group roles are also NOLOGIN with the expected group memberships and no elevated attributes.

No role, credential, schema, migration, secret or provider setting was changed.

## Hosting and provider boundary

- The connected Render workspace returned nine web services; a Marketplace BFF service is absent.
- No service was created, deployed or reconfigured. No plan/resource price was accepted or incurred.
- Supabase management integration does not expose the Auth OAuth provider enablement/callback configuration operation required here. Provider configuration and approved callback registrations remain unverified.
- No deployed BFF runtime exists in the inspected Cirvanna Render workspace, so provider-issued browser E2E cannot be run.
- No credentials were requested, displayed, copied or changed.

## Senior-engineer review and decision

The current PR code path was re-read through PKCE state creation/consumption, browser-state binding, token exchange, issuer/audience/JWKS validation, server-controlled `app_metadata` role extraction, session persistence, serialized refresh, revocation, session access, logout and the readiness probe. The current exact-head hosted checks pass. This is an engineering inspection, not an independent security review.

No new code defect was established in this run, so no speculative code edit was made. The PR's unusually large audit snapshot remains a reviewability concern. The PR is not approved for merge.

## Remaining REL-04 acceptance blockers

1. Independent security approval of the guarded staging identity provisioning procedure.
2. Authorized provisioning of the dedicated runtime LOGIN through a protected secret channel.
3. Verified OAuth provider configuration and approved callback URLs.
4. A confirmed zero-charge BFF runtime and protected secret binding.
5. Provider-issued browser login, refresh, logout, expiry, signing-key rotation and negative issuer/audience/role-isolation E2E against the deployed BFF.
6. Independent review and all required exact-head CI on the final candidate.

**Gate decision:** REL-04 remains `in_progress`; `verified_commit` remains null. Newly accepted gates: **0**. No percentage of the accepted remaining-work baseline is claimed.

## Additional database authorization verification — same execution

A second read-only PostgreSQL catalog query examined the two `auth_private` tables directly:

| Table | RLS | Owner | Policy | anon/authenticated SELECT | `cirvanna_bff_auth_app` |
|---|---|---|---|---|---|
| `pending_auth` | Enabled | postgres | `auth_private_bff_service_all`, role `cirvanna_bff_auth`, ALL | Both denied | SELECT/INSERT/UPDATE/DELETE granted |
| `sessions` | Enabled | postgres | `auth_private_bff_service_all`, role `cirvanna_bff_auth`, ALL | Both denied | SELECT/INSERT/UPDATE/DELETE granted |

This confirms the database-side least-privilege shape for the existing BFF group policy and denies direct Supabase client-role access. It does **not** prove a runtime connection because `cirvanna_bff_auth_runtime` is absent and the app role is NOLOGIN. No role or grant was changed.