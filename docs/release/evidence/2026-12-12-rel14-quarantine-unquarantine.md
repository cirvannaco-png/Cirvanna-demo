# REL-14 authenticated quarantine and unquarantine — 2026-12-12

**Gate:** REL-14 — Click It / Look It privacy, masking, authenticated deletion and propagation.  
**Schedule owner:** Evening.  
**Status:** IN_PROGRESS. Code and hosted regression/migration verification are implemented; external propagation, deployment and independent review remain unverified.  
**Canonical main SHA at session start:** `e15ad0717b1ac6635f0e249753f4025f9d0142f0`.  
**PR:** [#459](https://github.com/cirvannaco-png/Cirvanna-demo/pull/459).  
**Implementation candidate:** `9519bbdd97227ebe9e5fc088306cd86bc3b07548`.  
**Observed hosted run completion:** 2026-12-12 18:22:53 UTC / 21:22:53 Africa/Nairobi.

## Existing integration contract confirmed

The live Privacy Governance caller invokes:

- `POST /internal/v1/assets/{asset_id}/quarantine`
- `POST /internal/v1/assets/{asset_id}/unquarantine`

It sends request ID, one of the urgent rights reason codes, `unpublish_required=true`, and a resolution code on release. These routes were missing from the Asset Service.

## Implemented on PR #459

- Added durable `asset_quarantine_holds` records keyed by asset and rights-request ID. Multiple simultaneous rights cases cannot release each other's holds.
- Added authenticated quarantine and unquarantine routes with strict request validation.
- Quarantine locks the same-owner derivative tree and changes every eligible asset to `status=quarantined`; the existing owner-bound content route and publication approval path reject non-active rows.
- Previously approved/published assets move to `pending_review`; unquarantine never republishes them.
- Release is per request, idempotent after a committed release, and leaves the asset unavailable if another hold remains, consent is permanently revoked, the asset is deleted, or retention has expired.
- Replaying a released request ID is rejected.
- Derivative traversal is bounded to 1,000 assets and uses row locks; the quarantine transaction fails closed above that bound.
- Expired quarantined assets remain eligible for the purge worker; deletion cascades include quarantined descendants.
- SQLite and PostgreSQL retention timestamps are normalized to UTC before Python comparisons.
- Added migration `0006_asset_quarantine_holds.sql`. It adds the quarantined status, creates the hold table, enables RLS, revokes access from PUBLIC/client roles/Supabase `service_role`, and grants only the dedicated `asset_service_service` role.
- Added a dedicated PostgreSQL 17 lifecycle workflow.

The quarantine response explicitly states `origin_only=true` and `external_propagation_complete=false`. `unpublished=true` means Asset Service origin reads/publication are blocked; it does **not** claim CDN, cache, merchant, shared-link or backup purge completion.

## Hosted verification on implementation candidate

- Dedicated Asset Service regression suite: **81 passed, 3 warnings**.
- Existing Asset Service API/lifecycle suite: **81 passed, 3 warnings**.
- PostgreSQL 17 ordered migration chain: passed, including migration 0006, status constraint, hold table, RLS policy and role-privilege assertions.
- Asset Service container build in the dedicated workflow: passed.
- Existing private Asset / Virtual Try-On workflow: passed, including PostgreSQL migration, isolated dump/restore and container build.
- Architecture validation: passed.
- Privacy Governance workflow: passed.
- Appearance workflow: passed.
- Full multi-service container image matrix: still running at Vision Intelligence image step at the last poll; no final result claimed.

The earlier candidate `8ea821d62bdd6d72ea6d4c953027c61cdbf7739c` exposed a naive/aware timestamp mismatch in SQLite unquarantine tests (80 passed, 1 failed). UTC normalization was added and the later candidate above passed the regression suite. The failure is retained in CI history; it is not hidden.

## Provider and deployment verification

Read-only Supabase staging query confirmed:

- `public.asset_quarantine_holds` is not deployed.
- Existing `public.asset_objects` RLS is enabled.
- `anon` and `authenticated` lack SELECT on `asset_objects`.
- Supabase `service_role` still has SELECT and `BYPASSRLS=true`.
- The dedicated runtime-role migration is still in open PR #463 and has not been applied to staging.

No staging database mutation was performed. Migration 0006 is sequenced after the runtime-role migration 0005; the CI workflow creates a temporary role only when 0005 is absent on the current branch. PR #463 must be reconciled and merged before this production migration chain is eligible for deployment.

Render inspection found no Asset Service deployment in either connected workspace. The proposed private-service Free plan is not supported by Render's current free-tier terms. No service was provisioned or deployed; no paid resource was created.

## Hostile review findings and remaining acceptance blockers

1. Origin quarantine is implemented, but CDN/cache/merchant/shared-link propagation is not. The response does not claim that external propagation is complete.
2. Real object-store deletion, derivative deletion, cache invalidation, CDN purge and applicable backup/replica expiry remain unverified against a deployed provider.
3. Supabase runtime-role isolation is still an external dependency on PR #463; staging currently retains broad `service_role` SELECT/BYPASSRLS.
4. PR #459 has no submitted independent formal review. Repository main is unprotected.
5. No Asset Service staging deployment or real staging object lifecycle was exercised.
6. The full multi-service container matrix was still running at the last poll.

Click It and Look It remain separate. No face identification/search was added. No privacy safeguard was weakened. No gate acceptance, merge, deployment, or staging mutation is claimed.

## Next implementation target

Complete REL-14's real external propagation slice: qualify the already-used zero-cost-capable storage/CDN path and implement verifiable origin, derivative, CDN/cache and shared-link invalidation with retry/idempotency evidence. Do not mark the gate accepted until real provider E2E evidence and independent review exist.


## Additional origin-deletion verification and Supabase plan qualification

The Asset Service now uses `_delete_object_and_verify` for owner deletion, bulk deletion, parent/derivative deletion, scheduled expiry purge and upload-compensation cleanup:

1. Call the provider's S3-compatible `DeleteObject`.
2. Call `HeadObject` against the same bucket/key.
3. Mark `purge_completed_at` only when HEAD returns an explicit missing-object status (`404`, `NoSuchKey`, or `NotFound` with HTTP 404).
4. If the object remains or HEAD permission is denied/ambiguous, keep purge pending for retry.

New tests prove that a provider's successful DeleteObject acknowledgement is insufficient if HEAD still finds the object, and that HEAD permission failure cannot mark purge complete. On candidate `36235615efdce5aff6452bd9561346b9210a5677`, both Asset Service and dedicated quarantine workflows passed **83 tests, 3 warnings** each.

The connected Supabase organization was checked directly: organization `jxqdiqnuqougxgfpmzee` is on `tier_free`; project `cirvanna-staging` is ACTIVE_HEALTHY in `eu-central-1`. Supabase documentation states Smart CDN and manual CDN purge are Pro-and-above features; manual purge also requires a secret key. No upgrade or paid purge operation was attempted. See:

- [Supabase Smart CDN](https://supabase.com/docs/guides/storage/cdn/smart-cdn)
- [Supabase CDN cache purge](https://supabase.com/docs/guides/storage/cdn/purge-cdn-cache)
- [Supabase object deletion](https://supabase.com/docs/guides/storage/management/delete-objects)
- [Supabase private bucket caching troubleshooting](https://supabase.com/kb/troubleshooting/storage-private-bucket-files-still-accessible-after-remove-access-or-logout)

The current Asset Service uses the Supabase S3-compatible endpoint for object upload/read/delete/HEAD, not public or presigned Storage URLs. The active delivery inventory records private authenticated `no-store` delivery, and the publication route-guard tests reject direct public/presigned URL publication. The S3-compatible path is the documented cache-avoiding route. However, `legacy_public_object_urls.all_origins_enumerated` remains false and there is no deployed Asset Service or real staging object; therefore this is not proof that every historical/third-party cache or merchant/shared-link surface is absent. The release response continues to report `external_propagation_complete=false`.

No staging object was created/deleted, no staging migration was applied, no service was deployed, and no CDN plan upgrade was made.

## Exact-head hosted CI refresh

Candidate `36235615efdce5aff6452bd9561346b9210a5677`:

- Asset Service: passed, 83 tests (3 warnings), PostgreSQL migrations 0001–0004, isolated dump/restore, Asset Service container build.
- Quarantine lifecycle: passed, 83 tests (3 warnings), PostgreSQL 17 migration 0006, RLS/role privilege assertions and Asset Service container build.
- Architecture: passed.
- Privacy Governance: passed.
- Virtual Try-On: passed.
- Appearance: in progress at last poll.
- Full 17-service container matrix: in progress at the Appearance Intelligence image step at last poll.

No exact-head final success is claimed until the remaining Appearance and container-matrix checks complete.
