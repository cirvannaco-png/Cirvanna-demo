# REL-14 — Supabase endpoint binding and privacy-boundary hardening

**Observed:** 2026-12-14, Africa/Nairobi evening execution  
**Canonical main:** `e15ad0717b1ac6635f0e249753f4025f9d0142f0`  
**Candidate:** PR [#465](https://github.com/cirvannaco-png/Cirvanna-demo/pull/465), code changes through `8a1d6e8cb56111593f05f8933863247ac812ea2d`, stacked on PR #459. Later commits on the same branch update only the evidence and release ledger.  
**Gate state:** IN PROGRESS. No release-gate acceptance or verified commit is claimed.

## Implemented on the focused candidate branch

- Added one shared Supabase database/storage project-binding guard used by both readiness (`_verify_private_bucket`) and mutation (`_ensure_bucket_versioning_disabled`) paths.
- The guard requires HTTPS, rejects URL user-info, nonstandard ports, query strings and fragments, and requires the storage endpoint's project reference to match the configured database project.
- Supports both Supabase-documented S3 endpoint forms: `https://<project-ref>.supabase.co/storage/v1/s3` and `https://<project-ref>.storage.supabase.co/storage/v1/s3`.
- Added regression coverage for insecure endpoints, embedded credentials, nonstandard ports, query/fragment components, a spoofed hostname suffix, the canonical project endpoint, and readiness-path rejection before database/object I/O.
- Removed the main-only base-branch filter from the path-limited Asset Service PR workflow so stacked PRs run the same asset lifecycle suite. Push validation remains main-only.

Session commits:
- `66d982eff4168ea019348a0f6f040399edf59176`
- `5da9dee33494480a45da892e29d53b8248868931`
- `f9ce39d6498d597955e32d9d628e50211dd718cd`
- `3e74520f200bcfea05c06f289e540864bb04d0d7`
- `40640cc8dd1b34ee51e8677a5e38f455040f03dd`
- `1caa9d728ecfe0114decad6c27295ab098d10cea`
- `439cfb8ebe7f1e1782aa88a28d3bf51790877743`
- `8a1d6e8cb56111593f05f8933863247ac812ea2d`

## Exact-head CI and review

- Exact-head CI on `579712ec0e270b93d0167452d519866278a7f620` (the code candidate plus the first evidence/ledger update) reported Asset quarantine lifecycle **3 failed, 104 passed**. The three failures are existing Supabase catalog-fixture contract cases in `test_api.py` and `test_supabase_storage_rls.py`; the sibling PR #464 contains the fixture/migration correction and its exact head `f8e217957d8de9e42d6d9095d5091ac8c6193718` has 6/6 workflows green. PR #464 is not incorporated into #465 because both remain stacked on #459.
- Privacy Governance and Appearance CI passed on that same exact head.
- Container image build remained in progress at the last poll. The later commit `17596bc3378ea1220d394a356eea819cda0cd328` changes only this evidence document; it does not alter executable code.
- PR #465 has no submitted independent review. The parent PR #459 has two failing workflows and no independent review. PR #464 has no independent review. No merge or branch promotion was attempted.

## Read-only Supabase staging evidence

Project `cirvanna-staging` (`opmfudcofezmatqqsfho`) is ACTIVE_HEALTHY in Frankfurt, PostgreSQL 17.12. The organization is on the **Free** plan.

- `cirvanna-private-assets`: `public=false`, `versioning_status=DISABLED`; bucket RLS enabled.
- `storage.objects`: RLS enabled; no client-readable SELECT/ALL policy rows were returned.
- `storage.objects` and `public.asset_objects` currently have zero rows.
- Dedicated roles `asset_service_service`, `asset_service_app`, and `cirvanna_asset_service_login` are absent. Supabase `service_role` has `BYPASSRLS=true` and broad SELECT/INSERT/UPDATE/DELETE/TRUNCATE/REFERENCES/TRIGGER grants on `public.asset_objects`.
- Applied Asset Service migrations stop at `asset_objects_rls` (0004); runtime-role migration 0005 and quarantine-holds migration 0006 are not applied.
- Supabase Storage has a global CDN. Supabase documents Smart CDN automatic revalidation and manual CDN purge as Pro+ features. Deleting an object with Smart CDN enabled invalidates edge entries across tokens and transformations, with propagation taking up to 60 seconds; manual purge requires a server secret key and also does not clear browser caches. The connected organization is Free, so Smart CDN and manual purge are unavailable here. The behavior of any legacy CDN caching on this Free project was not tested; CDN deletion acceptance therefore remains unverified. References: [Smart CDN](https://supabase.com/docs/guides/storage/cdn/smart-cdn), [Purge CDN Cache](https://supabase.com/docs/guides/storage/cdn/purge-cdn-cache), [S3 compatibility](https://supabase.com/docs/guides/storage/s3/compatibility).

No staging DDL/DML, role creation, object upload/deletion, deployment, CDN purge, credential disclosure, paid provisioning, or production mutation occurred.

## Gate and repository snapshot

The fixed 23-gate ledger remains unchanged: **1 RELEASED, 15 IN PROGRESS, 7 BLOCKED**. REL-14 remains IN PROGRESS; no gate moved this session. Click It remains disabled. Look It remains separate. No public media delivery is enabled.

The fully paginated GitHub inventory at this run contained **460 branches (456 unique branch-head SHAs), 430 PRs (13 open, 274 merged, 143 closed-unmerged), and 37 issues (34 open, 3 closed)**. No branch was deleted and no force-push was performed. The repository's branch/commit register snapshot still requires refresh from its 2026-12-12 baseline. This run re-paginated the live inventory and recorded the exact counts above; the four new branch refs are the active PR branches #464–#467. The historical commit-disposition ledger is not yet fully reconciled against all 13 open PRs; no complete SHA disposition is claimed. No branch was deleted and no force-push occurred.

## Remaining acceptance evidence

- Independent security/privacy review of the exact candidate and its parent/stack.
- Authorized staging-only least-privilege role creation and migration, after independent approval.
- Deployed authenticated source and derivative deletion with idempotent retry/recovery.
- Verified denial through every media route and external propagation across replicas, backups, caches/CDN where applicable, merchant surfaces and shared links.
- Independent detector/licence/dataset evaluation and digest-bound assessor report.

**Next implementation target:** after independent review, reconcile PR #464's fixture/migration correction into the REL-14 parent stack, then rerun the exact-head Asset Service suite on PR #465 before attempting any provider-backed staging deletion test.
