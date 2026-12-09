# REL-14 Supabase private-storage readiness implementation — 2026-12-09

**Status:** Implementation merged; REL-14 remains IN_PROGRESS.  
**Main commit:** `77e01144ff97116ce0f996607400e346e7cb5eed`  
**Merged PR:** [#451](https://github.com/cirvannaco-png/Cirvanna-demo/pull/451)

## Implemented

- Added an explicit Supabase Storage provider mode to the private Asset Service.
- Requires server-only S3-compatible credentials, HTTPS, the canonical Supabase project endpoint shape and path-style addressing.
- Readiness verifies the exact bucket row in the same PostgreSQL project and requires `public=false`; missing rows, mismatched projects and database errors fail closed.
- Reports Supabase's non-versioned storage behavior separately from generic S3 bucket versioning.
- Added regression tests for private/public/missing bucket metadata, unavailable database verification, endpoint validation and provider configuration.

## Validation

All six exact-head checks passed on PR #451:
- Architecture validation
- Privacy Governance Service checks
- Private asset and Virtual Try-On checks
- Appearance look-session checks
- Asset Service tests
- Container image builds

The post-merge container image build was queued at the time of this record.

## Acceptance boundary

This does **not** pass REL-14. The Asset Service is not yet verified as deployed with the Supabase runtime credentials. No real source/derivative/replica/cache/CDN deletion propagation test was performed, no public-route inventory was independently assessed, and no independent privacy assessor report is bound to this commit. Click It remains disabled.

No database mutation, object upload/deletion, production deployment, or paid provisioning was performed.
