# REL-14 — 2026-12-15 endpoint, read-path and stack integration

**Run time:** 2026-12-15 08:38 EAT (05:38 UTC), Africa/Nairobi  
**Canonical repository:** `cirvannaco-png/Cirvanna-demo`  
**Canonical main:** `e15ad0717b1ac6635f0e249753f4025f9d0142f0`  
**PR:** [#465](https://github.com/cirvannaco-png/Cirvanna-demo/pull/465), based on PR #464  
**Code head tested:** `4dfc42c3065f8133c770521abaf9d04a89512309`  
**Gate state:** IN PROGRESS. No release-gate acceptance or verified commit is claimed.

## Work performed

1. Integrated PR #464's Supabase catalog fixture and PostgreSQL quarantine migration corrections into the #465 branch using a merge commit, preserving both parent histories. PR #465 now has base #464, is 18 commits ahead and 0 behind its base, and has a clean mergeability result. No branch was force-pushed and no PR was merged.
2. Hostile code review found that `_storage_config` rejected Supabase's documented canonical S3 hostname `https://<project-ref>.supabase.co/storage/v1/s3`, even though the project-binding helper accepted it. Updated configuration validation to accept both documented managed-project endpoint forms while rejecting nested project labels, unrelated hosts and incorrect paths.
3. Added configuration regression coverage for both documented endpoint forms and invalid hosts/paths.
4. Found that authenticated `read_asset_content` called `GetObject` without rechecking the database/storage project binding. Added a fail-closed project check before object reads and a regression proving a mismatched project prevents `GetObject`.
5. Preserved HTTPS-only, no embedded credentials, standard-port-only, no query/fragment and exact database/storage project binding on write/delete/read paths.
6. Updated the branch/PR disposition register with the current paginated inventory and REL-14 stack SHA sets.

## Exact-head validation

At code head `4dfc42c3065f8133c770521abaf9d04a89512309`:

- Asset quarantine lifecycle: **115 passed, 3 warnings**.
- PostgreSQL 17 migration sequence through Asset Service migration 0006 executed in CI; quarantine-hold RLS/role assertions passed.
- Privacy Governance Service checks: passed.
- Appearance look-session checks: passed.
- Container image build: in progress at last poll; not yet counted as passed.
- No independent review submission exists. A Codex security-review request was attempted; the connected review service returned a usage-limit response, so no review was produced.

The 115 passing tests are hosted exact-code-head evidence. They do not prove deployed provider behavior or release acceptance.

## Hostile review findings fixed

- Canonical S3 endpoint accepted by the helper but rejected by actual storage configuration: fixed with regression coverage.
- Authenticated content reads bypassed the newly introduced database/storage project-binding guard: fixed before `GetObject`, with a no-read-on-mismatch regression.

The storage-project guard now protects readiness, uploads, deletion, and authenticated reads. All deletion APIs and scheduled purge workers continue to call the shared verified-delete path; tombstone-before-provider-I/O, owner-scoped derivative traversal, retry leases and idempotent purge behavior were inspected. This source review is not a substitute for an independent reviewer.

## Provider and deployment evidence

Supabase staging remains read-only and on the Free plan. Existing observations remain: bucket private, versioning disabled, storage RLS enabled, zero asset rows, dedicated Asset Service runtime roles absent, and migrations 0005/0006 not applied to staging. No staging DDL/DML, role creation, object upload/deletion, deployment, CDN purge, production mutation or paid provisioning occurred.

Supabase's official S3 guide documents both `<project-ref>.supabase.co` and `<project-ref>.storage.supabase.co` endpoint forms: https://supabase.com/docs/guides/self-hosting/copy-from-platform-s3

Supabase's Smart CDN/manual purge capabilities remain Pro+; the current Free organization cannot provide the required CDN purge acceptance path. Browser cache, derivative, replica and backup deletion propagation remain unverified.

## Repository reconciliation

- Main SHA unchanged: `e15ad0717b1ac6635f0e249753f4025f9d0142f0`.
- 461 remote branches, 457 unique branch-head SHAs, 4 duplicate branch-head refs.
- 431 PRs: 14 open, 274 merged, 143 closed-unmerged.
- 37 non-PR issues: 34 open, 3 closed.
- Five newly observed branch refs (#464–#468) were added to the branch register with exact heads and PR associations.
- REL-14 SHA sets enumerated: #459 87, #464 7, #465 18; 112 commit SHA entries total with no duplicates across this sequential stack.
- The other 11 open PRs have 311 ahead commits by compare count but their individual commit SHA sets remain pending. 121 closed-unmerged PRs and 100 pending branch dispositions still require commit-level reconciliation.
- No branch deleted, no force-push, no direct main commit.

## Fixed 23-gate matrix

REL-01 PASSED. REL-02 through REL-10 IN PROGRESS. REL-11 BLOCKED. REL-12 IN PROGRESS. REL-13 BLOCKED. REL-14 IN PROGRESS. REL-15 IN PROGRESS. REL-16, REL-17, REL-18 and REL-19 BLOCKED. REL-20 and REL-21 IN PROGRESS. REL-22 BLOCKED. REL-23 IN PROGRESS.

No gate moved this session. The fixed denominator remains 23; the accepted remaining-work baseline is unchanged. REL-14 remains IN PROGRESS, with no verified commit. Click It remains disabled; Look It remains separate.

## Remaining acceptance

1. Finish the container image build on the tested code head.
2. Obtain an independent human security/privacy review of PRs #459, #464 and #465 as a stack.
3. Obtain explicit staging-only least-privilege runtime-role approval and verify the exact role/migration contract.
4. Execute authenticated source and derivative deletion against a real staging provider, including retry/recovery and access-denial checks.
5. Independently verify CDN/cache/shared-link/replica/backup deletion propagation. If Free-plan limitations prevent a required purge test, keep the gate blocked and identify the minimum zero-cost alternative or approved provider action.

**Next implementation target:** complete the REL-14 authenticated staging deletion propagation proof after independent review and explicit staging-role approval; do not move to another gate.


## 15 December provider recheck (read-only)

- Supabase project `opmfudcofezmatqqsfho`: `ACTIVE_HEALTHY`, PostgreSQL 17.12, Frankfurt, organization plan Free.
- Applied Asset Service migrations: 0001 base, 0002 lifecycle provenance, 0003 purge completion, 0004 asset RLS. Migrations 0005 runtime-role grants and 0006 quarantine holds are not applied to staging.
- `asset_service_service`, `asset_service_app`, and `cirvanna_asset_service_login` are absent. The `postgres` role is LOGIN with BYPASSRLS; `service_role` is NOLOGIN with BYPASSRLS. This is not an acceptable Asset Service runtime identity.
- `cirvanna-private-assets`: private, versioning disabled; `storage.objects` RLS enabled; zero storage-object rows, zero asset metadata rows, and zero storage-object policies.
- Render read-only inventory found no deployed Asset Service in the Cirvanna workspace; the only Cirvanna service is Catalog staging. No Asset Service deployment or real provider deletion transaction can be verified.
- All checks were read-only. No DDL/DML, role creation, upload/delete, production deployment, paid provisioning, or live payment occurred.
