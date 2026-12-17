# REL-14 object-version and backup deletion contract — 2026-12-17

## Ownership and disposition

- Workstream owner: Evening execution — Click It / Look It privacy, masking and deletion.
- Gate: REL-14 only.
- Status: IMPLEMENTED-UNVERIFIED; REL-14 remains `in_progress`.
- Observation baseline: `main` at `399ba6c32df7292fa30ed73b2e78dd2113eaa3d5`.
- Focused branch: `fix/rel14-require-version-and-backup-purge-2026-12-17`.
- PR: https://github.com/cirvannaco-png/Cirvanna-demo/pull/478
- Latest implementation head at record time: `16a2a13cb4280113236ada4626a95b994d54759c`.
- Unique branch commits: 4; base is current main with no behind commits at last comparison.
- Next action: obtain independent review and exact-head CI completion, then run a specifically approved synthetic staging deletion drill against the real content-lifecycle provider and verify source, derivatives, object versions, replicas, caches, CDN, merchant surfaces, shared links and backup-retention outcomes.

## Code change

Privacy Governance previously accepted a provider response containing only source, derivatives, replicas, cache, CDN, merchant surfaces and shared links as complete deletion propagation. It could therefore complete a rights-removal case without any evidence about historical object versions or backup copies.

The focused change:
- adds `object_versions` and `backups` to the required deletion surfaces;
- explicitly requests object-version deletion and backup purge only where permitted;
- tells the provider to respect backup retention policies and legal holds;
- leaves the rights case incomplete unless the provider reports every required surface;
- adds regression coverage for a provider that claims completion but omits version and backup evidence, and checks the full provider request.

The existing reviewer authorization and requester-authority checks remain unchanged. Click It ingress and Look It processing remain separate.

## Exact-head CI

For head `16a2a13cb4280113236ada4626a95b994d54759c`:
- Privacy Governance Service checks: run `50093932309`, SUCCESS.
- Architecture validation: run `50093932313`, SUCCESS.
- Container image builds: run `50093932380`, IN PROGRESS at last observation.
- No independent review was recorded. The automated code-review service reported a usage-limit failure; that is not a review.

## Read-only staging provider observation

Supabase connected project `cirvanna-staging` (`opmfudcofezmatqqsfho`) was read-only inspected on 2026-12-17:
- Project state: `ACTIVE_HEALTHY`, region `eu-central-1`.
- Organization plan: Free.
- Storage bucket `cirvanna-private-assets`: `public=false`, `versioning_status=DISABLED`.
- `public.asset_objects` row count: 0.
- `storage.objects` row count: 0.
- RLS is enabled on `storage.objects`, `storage.buckets` and `public.asset_objects`; the queried `pg_policies` inventory returned no policies for those three tables.
- Supabase's security linter reported one informational `rls_enabled_no_policy` finding for `public.asset_objects`. The absence of a policy is fail-closed for ordinary RLS roles, but it is not a proof of the full Asset Service runtime authorization path.

No provider object was created, changed or deleted. No destructive staging test, CDN invalidation, backup purge, deployment or production mutation was performed. These observations do not prove that an Asset Service is deployed or that deletion propagates end to end.

## Remaining acceptance evidence

- Independent privacy/security assessor report bound to the exact deployed release.
- Deployed content-lifecycle provider identity/version/configuration and authenticated request/response evidence.
- Real synthetic staging deletion with per-surface propagation timestamps and failure injection.
- Explicit backup retention/legal-hold behavior and restore-path verification.
- CDN and origin stale-read probes after revocation.
- Exact release-commit evidence before REL-14 can pass.

This record documents implementation and read-only provider observations only. It does not change the REL-14 status or Click It enablement rule.
