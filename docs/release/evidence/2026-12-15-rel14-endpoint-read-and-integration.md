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
- PostgreSQL 17 CI applied migrations 0001–0004, then created temporary test roles because `0005_runtime_role_grants.sql` is not present in this PR stack, then applied 0006 and passed quarantine-hold RLS/role assertions. This validates migration 0006 against temporary roles, not the actual 0005 runtime-role migration. PR #463 contains 0005 separately and remains an unreviewed dependency.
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


## Final exact-head CI and security-advisor recheck

- Asset quarantine lifecycle run [49472504085](https://github.com/cirvannaco-png/Cirvanna-demo/actions/runs/49472504085): **115 passed, 3 warnings**.
- Container image run [49472504094](https://github.com/cirvannaco-png/Cirvanna-demo/actions/runs/49472504094): **28/28 steps passed**, including all 22 service images, exact-candidate image IDs and the build manifest.
- Privacy Governance run [49472504120](https://github.com/cirvannaco-png/Cirvanna-demo/actions/runs/49472504120): passed.
- Appearance run [49472504196](https://github.com/cirvannaco-png/Cirvanna-demo/actions/runs/49472504196): passed.
- These checks ran on code-bearing head `4dfc42c3065f8133c770521abaf9d04a89512309`. Two subsequent commits, `980c3f1e308df7e5b544bbf4b06519cf93668257` and `9fb1bc5ffe26f1a085ed13eb8f06ba1721cd196f`, changed only the branch register and evidence documents; no executable code changed after the tested head.

### Staging security advisor and actual grants

The Supabase security advisor returned one INFO finding: `rls_enabled_no_policy` on `public.asset_objects`. A read-only privilege query confirmed:

- `anon` and `authenticated`: no SELECT/INSERT/UPDATE/DELETE privileges on `public.asset_objects`.
- `service_role`: SELECT/INSERT/UPDATE/DELETE and `BYPASSRLS=true`.
- `postgres`: LOGIN and `BYPASSRLS=true`.
- `asset_service_service`, `asset_service_app`, `cirvanna_asset_service_login`: absent.

The current staging state therefore has client access denied, but no dedicated least-privilege Asset Service runtime. The actual 0005 migration is still in separate PR #463; it has not been applied to staging. No database mutation was made.

### CDN, signed URLs and browser cache

Supabase documentation confirms that Storage assets are routed through its CDN; private buckets still enforce per-user access checks. Smart CDN automatic invalidation and manual purge are Pro+ features. With Smart CDN, deletion invalidation can take up to 60 seconds; manual purge requires the secret key; browser caches are not cleared by CDN purge; signed-URL expiry does not purge an edge cache entry. See:

- https://supabase.com/docs/guides/storage/cdn/fundamentals
- https://supabase.com/docs/guides/storage/cdn/smart-cdn
- https://supabase.com/docs/guides/storage/cdn/purge-cdn-cache
- https://supabase.com/docs/guides/storage/buckets/fundamentals

The active Asset Service writes `CacheControl="private, no-store, max-age=0"` and returns authenticated, owner-bound content with `Cache-Control: no-store, private`. The BFF calls the Asset Service through internal authenticated routes; no signed/public URL is returned in these active paths. Repository search found `generate_presigned_url` only in legacy source-candidate/intake artifacts, not the active Asset Service/BFF implementation. This reduces the active user-facing CDN surface but does not prove provider cache invalidation, browser-cache eviction, replica deletion or backup deletion. Those remain unverified.

The 0006 migration is transactional and idempotent for its intended schema, but there is no automatic destructive down migration; dropping quarantine holds would destroy rights evidence. Any rollback must be a reviewed forward-fix, not a blind table drop.


## 15 December evening execution — 20:17 EAT

**Run time:** 2026-12-15 20:17:37 EAT (17:17:37 UTC), Africa/Nairobi  
**Canonical main:** `e15ad0717b1ac6635f0e249753f4025f9d0142f0` (unchanged)  
**REL-14 code head verified:** `00e82f613e374d4aac9c76e52d5ce1eda65ddf21`  
**PR:** [#465](https://github.com/cirvannaco-png/Cirvanna-demo/pull/465), 36 commits above parent PR #464; #464 is now based directly on main and is 94 commits ahead. The consolidated #464/#465 stack is 130 unique commits, 0 behind main. PR #459 remains preserved as the 87-commit source PR and must not be merged independently.

### Exact-head verification

All four required workflow groups completed successfully on code head `00e82f613e374d4aac9c76e52d5ce1eda65ddf21`:

- [Asset quarantine lifecycle](https://github.com/cirvannaco-png/Cirvanna-demo/actions/runs/49597133595): Asset Service suite **121 passed, 1 skipped, 3 warnings**; PostgreSQL 17 catalog-policy integration **1 passed, 2 warnings**; Asset Service Docker image build passed.
- [Privacy Governance](https://github.com/cirvannaco-png/Cirvanna-demo/actions/runs/49597133541): passed, including PostgreSQL migration/isolated-restore and privacy contract steps.
- [Appearance](https://github.com/cirvannaco-png/Cirvanna-demo/actions/runs/49597133674): passed, including look-session/privacy-boundary tests, migration/isolated-restore and private image build.
- [Container image matrix](https://github.com/cirvannaco-png/Cirvanna-demo/actions/runs/49597133616): passed; all 22 service images built and the exact-candidate image-ID/build manifest steps completed.

No local test run is claimed. Hosted exact-head evidence is not independent security review or release acceptance.

### Fresh read-only provider verification

- Supabase staging `opmfudcofezmatqqsfho` is `ACTIVE_HEALTHY`, PostgreSQL 17.12, Frankfurt; organization plan is **Free**.
- `cirvanna-private-assets` is `public=false`, `versioning_status=DISABLED`; `storage.objects` RLS is enabled and no policies are present. Both storage-object and Asset Service metadata row counts are zero.
- Asset Service migrations 0001–0004 are present. Runtime-role migration 0005 and quarantine-holds migration 0006 are absent from staging.
- `asset_service_service`, `asset_service_app`, and `cirvanna_asset_service_login` do not exist. Existing `service_role` remains `BYPASSRLS=true`; this is not the required dedicated least-privilege runtime identity.
- Render read-only inventory across the connected workspaces shows no Asset Service deployment. The Cirvanna workspace currently has `cirvanna-catalog-staging-bpqz`, but no private Asset Service service. No provider-backed authenticated deletion transaction can therefore be run against the deployed service.
- Supabase Smart CDN automatic invalidation and manual purge are Pro+ capabilities. The connected organization is Free; no paid upgrade or paid resource was considered or provisioned.

All provider checks in this run were read-only. No staging or production DDL/DML, role creation, object upload/deletion, deployment, CDN purge, credential retrieval, or paid provisioning occurred.

### Hostile review and disposition

The code-path inspection traced the shared database/storage project guard through readiness, write/delete checks and authenticated content reads; the deletion helper still requires provider DeleteObject followed by an explicit missing-object HEAD response before purge completion. The current exact-head tests cover project mismatch, untrusted host/username combinations, endpoint URL restrictions, RLS and client-readable policy states. This is an execution-agent review, **not** the independent assessor review.

GitHub records no formal independent review on #464 or #465. The configured Codex review service previously returned a usage-limit response; no review result exists. No approval or merge was attempted. The parent/child stack remains preserved in open PRs.

### Fixed release matrix

No gate moved. The denominator remains 23: REL-01 PASSED; REL-02–REL-10 IN PROGRESS; REL-11 BLOCKED; REL-12 IN PROGRESS; REL-13 BLOCKED; REL-14 IN PROGRESS; REL-15 IN PROGRESS; REL-16–REL-19 BLOCKED; REL-20–REL-21 IN PROGRESS; REL-22 BLOCKED; REL-23 IN PROGRESS. Counts remain **1 PASSED / 15 IN PROGRESS / 7 BLOCKED**. REL-14 `verified_commit` remains null and Click It remains disabled; Look It remains separate.

**Accepted gate work this session:** 0. The session ambition and cumulative daily ambition are not credited: exact-head CI and provider inspection strengthen evidence but do not satisfy the gate's deployed-provider, external deletion-propagation or independent-assessment acceptance criteria. The accepted remaining-work baseline and fixed denominator are unchanged.

**Next implementation target:** after independent review and approved staging runtime identity, execute the first authenticated source-and-derivative deletion vertical slice against the real deployed Asset Service, including retry/recovery and cache/derivative access-denial verification.


## 15 December evening execution — 20:34:58 EAT

**Run window:** 2026-12-15 20:17:37–20:34:58 EAT (17:17:37–17:34:58 UTC), Africa/Nairobi  
**Canonical main:** `e15ad0717b1ac6635f0e249753f4025f9d0142f0` (unchanged)  
**Code head verified:** `819ecc6a35401570b116b435e43af96c12b23d48`  
**Current PR tip:** `45d2fb1f4dd4da17c877de8efd46393c330f9311` (one documentation-only branch-register commit after the tested code head). PR #465 is 46 commits above parent #464 and 140 ahead/0 behind main. Parent #464 is 94 ahead/0 behind main. PR #459's 87 commits are contained in #464; #465's code stack adds 45 commits. The tested consolidated REL-14 code stack is 139 unique commits.

### Implementation and hostile-review corrections

- Asset Service PostgreSQL connections now require a readable CA file via `ASSET_DATABASE_SSLROOTCERT`, force `sslmode=verify-full` and disable GSS encryption fallback. URL-supplied weaker `sslmode` values cannot be trusted. Missing/unreadable CA configuration fails closed with `ASSET_DATABASE_TLS_NOT_CONFIGURED`.
- The Render blueprint declares the CA path, and the Asset Service runtime user is a member of group 1000 so a mounted Render secret file can be read without running the service as root.
- Regression tests cover missing and nonexistent CA files and prove a URL requesting `sslmode=disable` is overridden by verified TLS configuration.
- Updated the Asset Service README with the required Supabase project CA file setup.

### Exact-head hosted verification

All four workflow groups passed on code head `819ecc6`:

- [Asset quarantine lifecycle](https://github.com/cirvannaco-png/Cirvanna-demo/actions/runs/49602255128): Asset Service **124 passed, 1 skipped, 3 warnings**; PostgreSQL 17 policy integration **1 passed, 2 warnings**; Asset Service image build passed.
- [Privacy Governance](https://github.com/cirvannaco-png/Cirvanna-demo/actions/runs/49602254862): **50 passed, 3 warnings**.
- [Appearance](https://github.com/cirvannaco-png/Cirvanna-demo/actions/runs/49602255026): **26 passed, 1 warning**.
- [Container image matrix](https://github.com/cirvannaco-png/Cirvanna-demo/actions/runs/49602254937): **22/22 service images built**, matrix and manifest completed successfully.

**Exact code-head CI:** 4/4 workflow groups successful. No local test result is claimed: the execution container could not resolve `github.com` for a repository clone; hosted exact-head CI is the test evidence. The subsequent branch-register commit changes documentation only; it does not alter executable code.

### Caller/worker hostile review — additional REL-14 blocker

The Appearance deletion worker retains failed asset IDs and retries them; Twin Registry persists a deletion outbox; Wardrobe's worker retries transient Asset Service failures. The Virtual Try-On rollback path does not meet the same standard: `_delete_output_asset` silently returns when Asset Service configuration is absent and swallows all `httpx.HTTPError` failures. The caller then marks the try-on job failed, while `TryOnStore.fail` does not persist the just-created `output_asset_id`; there is no durable retry record for that orphan. The output is uploaded with a 24-hour retention, but no deployed Asset Service or verified purge scheduler exists, so retention is not proof of eventual deletion. This path must be fixed before REL-14 acceptance. It was not modified in this session to avoid introducing an unreviewed, partial cleanup worker.

### Fresh read-only provider verification

- Supabase staging `opmfudcofezmatqqsfho`: `ACTIVE_HEALTHY`, PostgreSQL 17.12, Frankfurt; organization plan **Free**.
- `cirvanna-private-assets`: private, versioning disabled; `storage.objects` RLS enabled, zero policies; zero storage objects and zero Asset Service metadata rows.
- Migrations 0001–0004 are present; 0005 runtime-role grants and 0006 quarantine holds are absent. `asset_service_service`, `asset_service_app`, and `cirvanna_asset_service_login` are absent. Existing `service_role` still has `BYPASSRLS=true`.
- Supabase security advisor returned no warning or critical findings; that does not replace runtime/tenant-isolation tests.
- Render read-only inventory across connected workspaces shows no deployed Asset Service. The existing Cirvanna workspace has `cirvanna-catalog-staging-bpqz`, not the private Asset Service. Render's free tier does not offer the required private service; no paid plan was provisioned.
- Supabase Smart CDN automatic invalidation/manual purge is Pro+; the connected organization is Free. No CDN purge, DDL/DML, object upload/delete, deployment, credential retrieval or paid provisioning occurred.

### Repository reconciliation

- Live remote branches: **461**; unique branch-head SHAs **457**; duplicate-head groups **4**. All five branch pages were fetched.
- Pull requests: **431 total** — 14 open, 274 merged, 143 closed-unmerged. Issues: **37 total** — 34 open, 3 closed.
- All 14 open PR commit sets are SHA-enumerated at code head `819ecc6`: **543 commit references, 456 unique SHAs, 87 duplicate references**. All 87 duplicates are shared by #459 and #464; #464 is the consolidated parent. The other 11 open PR commit sets are enumerated.
- REL-14 stack: #459 87, #464 94, #465 45; unique stack 139. The current PR tip adds one documentation-only branch-register commit after the tested code head. No PR was merged.
- Four duplicate branch-head groups are recorded. 122 previously blank branch dispositions are now explicitly marked pending; three open-PR branches are reclassified as preserved in their active PRs. Branch disposition counts: 224 merged into main, 18 incorporated into active PRs, 178 pending, 21 superseded by mainline, 13 archived after preservation, 6 incorporated into main, and 1 main delivery destination.
- The 143 closed-unmerged PRs are fully inventoried, but only 22 have complete commit-SHA disposition; 121 remain pending. Of 178 pending branches, 100 still require a branch-to-main commit comparison. No branch was deleted, no force-push occurred and no direct main commit was made.

### Fixed 23-gate matrix

No gate moved. Denominator remains 23: REL-01 PASSED; REL-02–REL-10 IN PROGRESS; REL-11 BLOCKED; REL-12 IN PROGRESS; REL-13 BLOCKED; REL-14 IN PROGRESS; REL-15 IN PROGRESS; REL-16–REL-19 BLOCKED; REL-20–REL-21 IN PROGRESS; REL-22 BLOCKED; REL-23 IN PROGRESS. Counts remain **1 PASSED / 15 IN PROGRESS / 7 BLOCKED**. REL-14 `verified_commit` remains null. Click It remains disabled; Look It remains separate.

**Accepted gate work this session:** 0. The code hardening and passing CI improve implementation evidence, but no deployed authenticated deletion, derivative cleanup retry, external cache/backup/log propagation, independent security review or staging provider transaction has passed. The fixed accepted remaining-work baseline is unchanged; neither the 10% session ambition nor 30% daily ambition is credited.

**Next implementation target:** fix the Virtual Try-On rollback deletion gap by persisting orphaned output IDs and adding an idempotent, durable retry path with regression tests; keep ownership on REL-14.


### Post-snapshot documentation reconciliation — 20:39:56 EAT

The code head remains `819ecc6a35401570b116b435e43af96c12b23d48` and its four workflow groups passed. Two documentation-only commits followed that tested code head: branch/commit register `45d2fb1f4dd4da17c877de8efd46393c330f9311` and evidence/release-ledger `0f2934a7fbd63d105f46e819b753fc2b0338c088`. The current PR tip at this snapshot is `0f2934a7fbd63d105f46e819b753fc2b0338c088`, 47 commits above #464 and 141 ahead/0 behind main. The current open-PR aggregate therefore includes two additional documentation-only commits beyond the code-head SHA snapshot: 545 commit references, 458 unique SHAs, 87 duplicate references. The branch register's 543/456/87 enumeration is explicitly anchored to tested code head `819ecc6`; no executable code changed after it.
