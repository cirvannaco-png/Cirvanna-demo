# REL-14 continuation — 2026-12-12

**Observed at:** 2026-12-12 07:43 Africa/Nairobi (04:43 UTC)
**Schedule owner:** Evening Click It / Look It privacy, authenticated deletion and derivative protection
**Owned gate:** REL-14 only
**Canonical repository:** `cirvannaco-png/Cirvanna-demo`
**Current main ref:** `e15ad0717b1ac6635f0e249753f4025f9d0142f0`
**PR:** [#459](https://github.com/cirvannaco-png/Cirvanna-demo/pull/459)
**PR head at observation:** `0e6aaf3744a218419d0f77adcad726882f225d64`
**PR comparison against current main:** 36 ahead / 0 behind (GitHub compare API).
**PR metadata base SHA:** `4fbb25512365a4bcf28137f47bd6b369c42136d4`; current main is two commits ahead of that recorded PR base. Compare API confirms the PR head contains current main, but the metadata/base discrepancy should be rechecked before promotion.

## Exact-head CI

All five required PR workflow groups completed successfully on exact head `0e6aaf3744a218419d0f77adcad726882f225d64`:
- Architecture validation
- Privacy Governance Service checks
- Private asset and Virtual Try-On checks
- Appearance look-session checks
- Container image builds

The prior CI evidence was initially reported as still running; the current exact-head poll now confirms completion. This remains hosted CI evidence, not a deployed provider transaction.

## Hostile review — newly recorded promotion hold

Reviewed the exact PR diff and the active REL-17 runtime-role PR #463.

A migration-number collision exists in the same directory:
- This PR: `0004_asset_objects_rls.sql`
- PR #463: `0004_runtime_role_grants.sql`

Both claim version 0004. The REL-14 migration only revokes `anon` and `authenticated`; it does not revoke the broad `service_role` direct grants or its `BYPASSRLS` privilege. PR #463 supplies the stronger dedicated NOLOGIN/NOBYPASSRLS group role and grants/policy. The two PRs must be reconciled into one canonical, uniquely ordered migration chain before promotion.

A further verification gap: PR #459's current `.github/workflows/virtual-try-on.yml` applies migrations 0001–0003 and does not apply `0004_asset_objects_rls.sql`. Therefore the green workflow does not prove that migration executes. PR #463 separately changes this same workflow and applies its own 0004. This overlap must be resolved with the REL-17 owner; no concurrent edits were made to the shared workflow or test file.

A detailed coordination/promotion-hold comment was posted on PR #459 (GitHub issue comment ID `7644656238`). No files in PR #463 were changed.

## Staging provider verification — read-only

Supabase project `cirvanna-staging` (`opmfudcofezmatqqsfho`) is reported ACTIVE_HEALTHY in `eu-central-1`.
- `public.asset_objects` has RLS enabled, zero rows, and no policies.
- `anon` and `authenticated` have no direct table grants.
- `service_role` retains broad SELECT/INSERT/UPDATE/DELETE and other direct table grants and has `BYPASSRLS=true`.
- `asset_service_service` does not yet exist in staging.
- Security advisor reports the informational `rls_enabled_no_policy` finding.
- The private bucket remains metadata-confirmed `public=false`; no objects were created, read or deleted.
- No Edge Functions are deployed.

No DDL, data, bucket, object, secret, credential, or deployment mutation was performed.

## Alternative provider assessment (Render excluded)

- DigitalOcean account: reported $0 current balance/usage, but trial account is in warning state with a maximum-Droplet restriction. No Droplets exist. This is not a verified available deployment path.
- AppDeploy: connected account is on Free plan with credit-based usage; the existing PAMASMMA app consumed 2.913907249 credits in December. This is not proven zero-cost for deploying the Asset Service; no deployment attempted.
- Supabase: database and Storage are available, but the current integration does not provide a verified zero-cost container runtime for this FastAPI service.
- Neon: available for database inspection; no verified zero-cost container runtime or private-object lifecycle alternative established.

Render was not used. No charges or paid resources were incurred by this session. No new resources were created.

## Live inventory reconciliation

Paginated GitHub REST API:
- Branches: 455 refs across pages (100, 100, 100, 100, 55); 455 unique names, 451 unique head SHAs, four repeated head SHAs; zero protected branches.
- Pull requests: 426 total (9 open, 274 merged, 143 closed unmerged).
- Open PRs: #463, #462, #461, #459, #403, #394, #390, #388, #365.
- Complete unique-commit ancestry/disposition for all branch heads and all closed-unmerged PR commit sets is not complete. No branch was deleted, force-pushed, or closed by this session.

## Fixed release ledger

The canonical machine-readable `docs/release/release-gates.json` still has 23 gates and reports:
- 1 passed
- 15 in progress
- 7 blocked

Its latest_verification snapshot is dated 2026-12-09 and points to an older canonical main SHA; the README contains a stale conflicting summary. The machine-readable registry remains the status source, but its verification snapshot and the README need a later reviewed refresh. REL-14 remains `in_progress`, with no verified_commit. No gate moved in this session; accepted gate movement is 0/23 and accepted remaining-work reduction is 0%.

## Acceptance still missing

1. Reconcile the #459/#463 migration numbering and least-privilege role design; make PostgreSQL CI execute the complete ordered migration chain and assert role flags, grants, RLS policy and denied client access.
2. Obtain independent review on the exact candidate; GitHub currently reports zero submitted reviews and zero inline review threads on #459. Owner-confirmed review information is not substituted for a formal independent review.
3. Establish a verified zero-charge staging runtime and securely configure dedicated DB LOGIN, S3 credentials and internal/cron secrets through a secret manager after the required security approval.
4. Execute real authenticated upload/read/denial/deletion/replay transactions against the provider.
5. Verify source, derivative, replica, CDN/cache, shared-link and applicable log/backup purge propagation with failure injection.
6. Obtain independent privacy assessment tied to exact deployed route inventory and immutable release digest.

Click It remains disabled. Look It remains separate. No face identification/search, production mutation, live payment, paid provisioning, credential disclosure, merge, branch cleanup or gate pass occurred.

**Next implementation target:** reconcile the REL-14 and REL-17 Asset Service migration chain after the active REL-17 owner completes review/coordination; then extend PostgreSQL CI to execute the unique ordered chain and prove least-privilege runtime grants before any staging application.
