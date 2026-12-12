# REL-14 Supabase Storage RLS verification — 2026-12-12

**Observed:** 2026-12-12 07:48 Africa/Nairobi (04:48 UTC)
**Gate:** REL-14 — Click It / Look It privacy, authenticated deletion and derivative protection
**Gate status:** IN_PROGRESS; no acceptance movement
**Main:** `e15ad0717b1ac6635f0e249753f4025f9d0142f0`
**PR:** [#459](https://github.com/cirvannaco-png/Cirvanna-demo/pull/459)
**Branch:** `fix/rel14-supabase-rls-readiness-current-main-2026-12-09`
**Code commit:** `c6ddde4f28b3e82379091a8edb4e6793aa374085`
**Regression-test commit / observed head before this note:** `bdb91c33f08d8d0067ca31a523913b4bd57b08a9`

## Concrete provider finding

Read-only PostgreSQL inspection on the existing Supabase staging project `opmfudcofezmatqqsfho` confirmed:

- `storage.objects` grants SELECT, INSERT, UPDATE and DELETE to both `anon` and `authenticated`.
- No policies currently exist on `storage.objects`.
- `storage.objects.relrowsecurity = true`; `relforcerowsecurity = false`.
- `public.asset_objects.relrowsecurity = true`; `relforcerowsecurity = false`.
- The absence of client policies is protective only while RLS remains enabled. The Asset Service readiness function previously checked client-readable policies but did not verify the RLS prerequisite itself.

No database object was changed. No credentials were retrieved. No object upload or deletion was performed.

## Implementation and regression tests

- `c6ddde4f28b3e82379091a8edb4e6793aa374085`: Supabase private-bucket readiness now queries PostgreSQL catalog metadata and fails closed unless `storage.objects.relrowsecurity` is exactly true. This is necessary because staging grants client roles table privileges.
- `bdb91c33f08d8d0067ca31a523913b4bd57b08a9`: added isolated regression tests for RLS disabled, RLS metadata missing, and RLS enabled with no client-read policies.

The code change does not enable or alter provider RLS. It detects unsafe configuration and refuses readiness. Staging currently reports RLS enabled, so the new predicate is consistent with observed provider state.

## Hosted validation

On exact head `bdb91c33f08d8d0067ca31a523913b4bd57b08a9`, GitHub Actions started all five PR workflow groups. Architecture validation completed successfully. Asset Service / Virtual Try-On, Appearance, Privacy Governance and Container Image workflows were still in progress at the observation point. No local test execution is claimed. The exact final head must be rechecked after this evidence commit.

## Integration and independent review blockers

- PR #459's base was refreshed to current `main` (`e15ad0717b1ac6635f0e249753f4025f9d0142f0`); compare reports 0 commits behind.
- PR #463 independently introduces `0004_runtime_role_grants.sql`, colliding with PR #459's `0004_asset_objects_rls.sql`. A review comment was posted on PR #463 (comment ID `7644712529`) requesting coordinated migration ordering and an explicit approved LOGIN-principal role-membership/SET ROLE strategy. No migration was applied.
- PR #459 has zero submitted independent reviews and zero review threads at the latest check.
- Main remains unprotected; no merge or branch-protection bypass was attempted.

## Acceptance boundary

REL-14 remains IN_PROGRESS. This work verifies a fail-closed readiness predicate and its regression coverage; it does not prove a deployed Asset Service, authenticated real-provider upload/read/delete, derivative purge, CDN/cache/replica/backup/log deletion, or independent privacy/security assessment. Click It remains disabled and Look It remains separate.

No Render action, paid provisioning, production deployment, production database mutation, secret disclosure, or live payment occurred.
