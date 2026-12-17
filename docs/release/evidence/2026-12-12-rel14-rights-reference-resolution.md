# REL-14 authenticated image-rights asset resolution — 2026-12-12

**Gate:** REL-14 — Click It privacy, rights and child safeguards.  
**Status:** IN_PROGRESS; code implemented and hosted verification underway. No release acceptance or promotion is claimed.  
**Main SHA:** `e15ad0717b1ac6635f0e249753f4025f9d0142f0`.  
**PR:** [#459](https://github.com/cirvannaco-png/Cirvanna-demo/pull/459).  
**Branch:** `fix/rel14-supabase-rls-readiness-current-main-2026-12-09`.  
**Candidate head at evidence capture:** `eceb2c336f6052f5a85a656e6320ad2912fa57da`.

## Implemented

The Asset Service now implements the documented Privacy Governance content-lifecycle lookup contract:

- Strict request model accepts only `purpose=image_rights_request`.
- The route requires the existing server-only Asset Service bearer token.
- It resolves only an active, non-expired PNG asset; Twin mesh representations are excluded.
- Unknown, tombstoned, expired, malformed, and non-image references fail closed.
- The response contains only the opaque asset ID and boolean resolution state; it does not disclose owner, purpose, parent, object key, or content metadata.

Regression coverage includes authentication, active lookup, tombstone/expiry denial, malformed/unknown references, purpose validation, and Twin mesh exclusion.

## Session commits

- `0937edb8d84c8595088a2a6dd6d48fbbcc137b48` — initial authenticated resolution endpoint.
- `a9b902c2e8779d48b37fdeb95bf7da64ab20080e` — first regression test module.
- `b0cf1cd91480c4dac557b90d60e5e23999f14c7a` — completed active/expired/tombstone/validation tests.
- `bcf4107233ff28f8b6924c01be136eec7484b3eb` — corrected malformed-reference expectation.
- `098b30a7299459bdece59ab4b94cb6670d928f30` — restrict resolution to PNG images and exclude representation assets.
- `eceb2c336f6052f5a85a656e6320ad2912fa57da` — mesh-exclusion regression.

## Exact-head CI at capture

Candidate `eceb2c336f6052f5a85a656e6320ad2912fa57da` is 53 commits ahead and 0 behind main.

- Architecture: passed.
- Privacy Governance: passed.
- Private Asset / Virtual Try-On: passed, including the Asset Service test suite, PostgreSQL migrations 0001–0004, isolated dump/restore, and Asset Service container build.
- Appearance: passed.
- Full container image matrix: still running; the Vision Intelligence image step was active at capture.

No local test execution is claimed. Hosted test evidence is tied to the exact candidate SHA above.

## Live provider verification

Read-only Supabase checks against `cirvanna-staging` confirmed:

- The private asset bucket is `public=false`; Storage RLS is enabled.
- The bucket currently contains zero objects.
- `public.asset_objects` has RLS enabled.
- `anon` and `authenticated` have no SELECT privilege on `public.asset_objects`.
- `service_role` retains SELECT/INSERT/UPDATE/DELETE privileges and `BYPASSRLS=true`.
- The queried roles contain no dedicated Asset Service runtime role.

This is not a real upload, read, quarantine, deletion, derivative, cache, CDN, or backup propagation test. No staging data was mutated.

## Hosting and cost boundary

Render inspection found no Asset Service deployment in either connected workspace. The existing Blueprint remains unapproved with no managed resources. Its planned private service uses `plan=free`, but Render's current free-tier documentation states that Free instances are available only for web services, Postgres, and Key Value; other service types do not support Free instances. Free web services also cannot receive private-network traffic. See [Render free instances](https://render.com/docs/free) and [Render service types](https://render.com/docs/service-types).

No deployment or provisioning was approved or performed. A paid private service is outside the user's zero-charge authorization.

## Remaining acceptance blockers

1. The remaining Privacy Governance content-lifecycle routes (`quarantine`, `delete`, and `unquarantine`) are not implemented as a complete provider-backed contract.
2. Quarantine must persist its own state and must not accidentally undo a prior user revocation.
3. Deletion must prove origin, derivative, cache, CDN, merchant/shared-link and applicable replica/backup propagation; the Asset Service alone cannot truthfully return complete propagation.
4. The dedicated runtime-role migration is being handled by the separate REL-17 PR #463 owner. This REL-14 schedule did not modify that workstream or its overlapping files.
5. Independent privacy/security review is absent; GitHub reports zero submitted PR reviews. Main is unprotected.
6. No real staging objects exist to exercise the lifecycle.

Click It remains disabled. Look It remains separate. No gate moved, no merge occurred, and `verified_commit` remains null.

## Next action

Continue REL-14 by implementing and testing the remaining authenticated content-lifecycle quarantine/unquarantine and origin-purge contract, without claiming CDN/cache/backup completion until real provider evidence exists.
