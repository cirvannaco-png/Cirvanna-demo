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


---

## Execution refresh — 2026-12-19 21:09 Africa/Nairobi

### Exact repository and PR state
- Main baseline verified from PR base metadata: `399ba6c32df7292fa30ed73b2e78dd2113eaa3d5`.
- PR #478 head before this evidence refresh: `bd065e045fb9649ba7025ac809e26187702b58f6`; PR comparison reports 8 commits ahead and 0 behind.
- Exact-head CI: Architecture validation run `50127666378` SUCCESS; Privacy Governance Service checks run `50127666606` SUCCESS; Container image builds run `50127666217` SUCCESS.
- GitHub review submissions: none. CI is not independent approval.
- This refresh is evidence-only; it does not represent provider integration or gate acceptance.

### Hostile caller/provider contract trace
- Privacy Governance calls `POST /internal/v1/assets/{asset_id}/delete` with a JSON payload containing `request_id`, `resolution_code`, and deletion flags.
- The Asset Service code inspected on the active REL-14 stack exposes `DELETE /v1/assets/{asset_id}`, which requires `X-Asset-Owner-ID` and `Idempotency-Key`, with expected-purpose and expected-parent headers available on the hardened branch.
- The Asset Service also exposes `POST /internal/v1/assets/delete` for parent-scoped bulk deletion; that contract requires trusted `subject_id`, `asset_ids`, `purpose`, `parent_id` and `idempotency_key`.
- No asset-specific `POST /internal/v1/assets/{asset_id}/delete` route was found in the inspected Asset Service implementation. Privacy Governance's resolve operation returns an opaque `asset_id`, not owner, purpose or parent. The caller therefore cannot safely synthesize the single-asset request from its current response.
- Do not copy requester identity into the owner header or infer purpose/parent. The caller and Asset Service need a compatible authenticated rights-removal contract that derives the authoritative scope inside Asset Service and binds retries to the rights `request_id`.

### Current provider checks (read-only)
- Supabase project `cirvanna-staging` (`opmfudcofezmatqqsfho`) is `ACTIVE_HEALTHY`; project region `eu-central-1`.
- Bucket `cirvanna-private-assets` is private, versioning is `DISABLED`, and its current object count is 0.
- RLS is enabled on `storage.objects`, `storage.buckets` and `public.asset_objects`; the queried policy inventory is empty. Supabase security lint reports one informational `rls_enabled_no_policy` finding for `public.asset_objects`.
- Supabase staging has no deployed Edge Functions.
- The inspected Cirvanna Render workspace has no private services. The installed Render private-service guidance states private services require paid plans; the checked repository blueprint's `plan: free` cannot satisfy the private-service requirement. No public-web substitution or paid provisioning is acceptable under the current zero-cost authorization.

### Disposition
- PR #478 remains OPEN and unmerged; REL-14 remains `in_progress`.
- This is an implemented code change with green CI, but it is **not verified in staging**.
- No database writes, storage mutations, object deletion, backup purge, deployment, credential changes or production operations were performed.
- Independent privacy/security review remains absent.
- Required next action: implement and verify a real, authenticated Asset Service rights-removal contract with server-derived owner/purpose/parent, request-id idempotency and truthful per-surface receipts; then execute the synthetic staging drill only after a compatible zero-cost private runtime is available.


---

## Execution refresh — 2026-12-20 20:29 Africa/Nairobi

### Shared ownership and disposition
- Schedule owner: Evening execution.
- Exclusive gate: REL-14 — Click It / Look It privacy, masking, authenticated deletion and propagation.
- Gate state: IMPLEMENTED-UNVERIFIED; main registry remains `in_progress` and Click It remains disabled.
- Main baseline: `399ba6c32df7292fa30ed73b2e78dd2113eaa3d5`.
- Focused PR: #478, branch `fix/rel14-require-version-and-backup-purge-2026-12-17`.
- Implementation commit: `d28e89d3f464f8ba81e68b8403574960ec44a722`.
- Regression-test commit: `3ed534bf5e5e90500d481611dbf9c502e594186e` (head when this refresh was authored).

### Additional production-safety fix
The deletion completion predicate now requires the content-lifecycle response to echo the exact current rights `request_id` and `asset_id`. It rejects non-string entries in `deleted_surfaces` before set comparison. Regression tests cover mismatched request IDs, mismatched asset IDs, malformed surface entries, and verify that a rejected receipt leaves the rights case in `under_review` rather than completing it.

### Exact-head validation
On head `3ed534bf5e5e90500d481611dbf9c502e594186e`:
- Privacy Governance workflow run `50657473926`: SUCCESS; 54 tests passed, 3 warnings.
- Architecture workflow run `50657473948`: SUCCESS; source-lineage integrity passed for 544 candidate provenance entries; architecture tests and secret-pattern scan passed. Release remains blocked by the fixed 23-gate acceptance requirements.
- Container image workflow run `50657473905`: IN PROGRESS when this refresh was authored; 23 service image build steps are part of the workflow.
- GitHub review submissions: none.
- Reviewer request to project-approved `@malibanks` was not registered; repository collaborator permission lookup returned null. No independent approval is claimed.

### Hostile review and provider boundary
- The new response-identity check closes a concrete stale/cross-request receipt acceptance defect in Privacy Governance.
- The existing Asset Service route inventory still does not expose the Privacy Governance caller's `/internal/v1/assets/{asset_id}/delete` contract. The rights caller cannot safely manufacture owner, purpose or parent identifiers; do not copy requester identity into owner scope or infer those fields.
- The external provider qualification registry still marks PRIV-02 content lifecycle/CDN revocation as blocked.
- Read-only Supabase checks: project `opmfudcofezmatqqsfho` is `ACTIVE_HEALTHY`; `cirvanna-private-assets` is private; storage and asset tables have RLS enabled, zero matching policies, and zero stored objects. These observations do not prove the runtime authorization or deletion path.
- Read-only Render inventory in Cirvanna `My Workspace`: no private services; only the existing free catalog web service is present among Cirvanna services. No compatible zero-cost private Asset/Privacy runtime is available in that workspace.

### Remaining acceptance and next action
A real, authenticated content-lifecycle/Asset Service rights-removal contract must derive owner, purpose and parent from authoritative server-side asset metadata, bind retries/idempotency to the rights request ID, and return exact asset/request-bound per-surface receipts. It must be exercised against an authorized zero-cost private runtime and real provider before any deletion completion can be trusted. CDN/cache, backup retention/legal hold, origin stale-read and restore-path evidence remain absent.

No staging database mutation, storage object creation/deletion, backup purge, CDN invalidation, production deployment, paid provisioning or privacy safeguard weakening occurred. No release-gate state was changed.

---

## Execution refresh — 2026-12-25 18:52 Africa/Nairobi

### Exact repository and branch reconciliation
- Canonical main: `399ba6c32df7292fa30ed73b2e78dd2113eaa3d5`.
- Remote branches: 471; unique branch head SHAs: 466 (GitHub branch API, five fully paginated pages).
- Pull requests: 441 total; 23 open, 418 closed (275 merged, 143 closed unmerged). The full REST collection was paginated; closed PR search counts were cross-checked in date partitions.
- PR #478 remains open and based on main. New code/test head: `bee92782f990e0dc26a3b5c7b719c621dbca0a76`; the latest evidence-only branch commit follows it.
- PR #474 remains an active stacked Asset Service dependency. No overlapping Asset Service files were edited.

### New retry/idempotency hardening
- The CONTENT_LIFECYCLE deletion POST now sends `Idempotency-Key: <rights request_id>` for `/delete` operations only.
- The same stable rights request ID is already included in the deletion body. Replays after timeouts or a database commit failure therefore present the provider with the same operation key.
- Non-delete provider calls do not receive this header.
- Added a regression test that exercises the real `post_trusted` HTTP wrapper with a fake transport and verifies the stable header is present only on deletion calls.
- This is caller-side idempotency-key propagation, not proof that the external provider persists or honors the key. Provider-side deduplication and a real retry/timeout drill remain required.

### Exact-head hosted validation
For head `bee92782f990e0dc26a3b5c7b719c621dbca0a76`:
- Privacy Governance Service checks: run `51810516231`, SUCCESS; 55 tests passed, 3 warnings; PostgreSQL migration, seed, dump and isolated restore steps passed.
- Architecture validation: run `51810516206`, SUCCESS.
- Container image builds: run `51810516202`, IN PROGRESS at evidence-record time.
- Local test execution was attempted by cloning the public repository, but the runtime could not resolve github.com; no local test result is claimed.
- GitHub review submissions: 0; independent privacy/security review remains absent.

### Fresh provider and deployment qualification
- Supabase `cirvanna-staging` is ACTIVE_HEALTHY. Security advisor reports one INFO `rls_enabled_no_policy` finding on `public.asset_objects`. No provider data or policies were changed.
- Supabase docs checked 25 Dec: object versioning is Public Alpha; delete without version ID leaves a delete marker; permanent per-version removal requires version ID; `emptyBucket` removes every version/marker asynchronously and is destructive; SQL deletion of `storage.objects` is not a valid object-deletion method. Free plan has no automatic database backups. Manual Smart CDN purge is Pro+.
- Render read-only inventory: no private services in the Cirvanna workspace; current blueprint deploys catalog only and does not deploy Privacy Governance or a Content Lifecycle provider. Render Free web services cannot receive private network traffic; private services have no Free compute tier.
- Cloudflare read-only account check: one account, two R2 buckets named `pamasmma-production` and `pamasmma-staging`; no zones. No Cirvanna R2 bucket or Cloudflare CDN zone is configured in this account. No resources were changed.

### REL-14 disposition
- Gate remains IN_PROGRESS / IMPLEMENTED-UNVERIFIED; no gate movement.
- Privacy Governance README explicitly describes the service as not production-enabled and requires five authenticated provider health checks. The Render blueprint contains no Privacy Governance deployment or CONTENT_LIFECYCLE provider.
- The code-level idempotency key is now transmitted, but the provider's deduplication contract, deployed identity/configuration, real deletion surfaces, cache/origin stale-read probes, backup retention/restore behavior, and independent review remain unverified.
- Click It remains disabled; Look It remains separate.
- No deployment, paid resource, database mutation, storage mutation, CDN purge, backup purge or production operation was performed.

