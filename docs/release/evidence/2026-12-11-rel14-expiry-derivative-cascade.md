# REL-14 expiry cascade and source/derivative serialization — 2026-12-11

**Gate:** REL-14 — Click It / Look It privacy, masking, authenticated deletion, and derivative lifecycle.  
**Status:** IN_PROGRESS; implementation evidence only. No release-gate acceptance or promotion is claimed.  
**Main at verification:** `e15ad0717b1ac6635f0e249753f4025f9d0142f0`.  
**Focused PR:** [#459](https://github.com/cirvannaco-png/Cirvanna-demo/pull/459).  
**Branch:** `fix/rel14-supabase-rls-readiness-current-main-2026-12-09`.

## Existing blocker addressed

The expiry worker previously selected expired assets independently and did not traverse source-linked derivatives. A derivative stored under a different parent could therefore remain active and readable after its source expired. Derivative upload also needed serialization against a concurrent expiry tombstone.

## Changes on the focused branch

- `d36d1fb7a64416224aefbde1e544b081c442729b`: lock the owner-scoped source row during derivative creation; cascade expiry through same-owner descendants; tombstone and revoke before object-store deletion; retain bounded rediscovery behavior.
- `c3b384d7abe718fc1bd02f4645ffd55c0bae61a9`: add a regression for an expired source and a longer-lived derivative under a different parent.
- `4e929b9d84e0dca578641538f4f3354c957d3492`: constrain pending descendant rediscovery to the same owner.
- `4da405d535fcffc2c54297c7c894850eee5c1b38`: fix the regression's SQLite timestamp assertion by normalizing a naive SQLite datetime to UTC before comparison. This corrects the test harness, not production behavior.

## Verification

- Exact-head CI before the test-harness correction: 57 passed, 1 failed. Failure was the new assertion comparing SQLite's timezone-naive datetime to an aware UTC datetime; no production assertion failed.
- The corrected test was pushed as `4da405d535fcffc2c54297c7c894850eee5c1b38`.
- Exact-head CI for that SHA was started; Architecture and the Virtual Try-On job had completed successfully at the last poll. Asset Service, Privacy Governance, Appearance and container image jobs were still running.
- Previous-head CI showed the Asset Service job failure; the new exact-head result is not yet accepted.
- The code path and regression were inspected. No real provider transaction, staging deployment, CDN/cache/replica/backup purge, or independent security review is evidenced here.

## Remaining REL-14 acceptance

1. Exact-head CI must pass after the timestamp test correction.
2. Mali's review must be recorded against the current candidate SHA (GitHub currently returns zero submitted PR reviews).
3. Deploy the private Asset Service to a verified zero-cost staging target after required runtime credentials are configured through the provider's secret manager.
4. Execute authenticated source/derivative deletion against the real provider and prove all objects and access paths are gone, including replicas, CDN/cache, logs and backups as applicable.
5. Obtain an independent privacy/security assessment tied to the release digest.

Click It remains disabled. Look It remains separate. No merge or gate promotion is authorized by this evidence note.

## Read-only staging provider observation (2026-12-11)

Supabase project `opmfudcofezmatqqsfho` was queried read-only:
- `storage.buckets` reports `cirvanna-private-assets` with `public=false`.
- `pg_policies` reports no policies on `storage.objects`.
- Supabase project checks reported security, performance and health checks complete with no warning findings at the queried severity.

This confirms only current bucket visibility and absence of object-table policies. It does not prove that S3 credentials work, that the Asset Service is deployed, or that object uploads, reads, deletes, derivatives, cache/CDN invalidation, replicas or backups are correctly handled. No object data was created or deleted.

## Additional hostile-review finding and remediation

Review of every deletion entry point found that the authenticated single-asset endpoint `DELETE /v1/assets/{asset_id}` still deleted only the requested row and did not lock the source before deletion. That left a race with derivative creation and could leave cross-parent derivatives active after a source deletion.

- `cfbdcaec95d99c2ca2c3e0ea1753dff2d4b7e7b2`: the single-asset endpoint now locks the owner-scoped source row, discovers and locks all same-owner source-linked descendants, tombstones/revokes the entire lineage before provider I/O, and records per-object purge completion for idempotent retries.
- `35f6814085d259049bfa354a661ed8bf08036e62`: adds a regression proving authenticated single-source deletion removes a cross-parent derivative, revokes both rows and replays idempotently.
- Exact-head Asset Service CI on `35f6814085d259049bfa354a661ed8bf08036e62`: API/lifecycle tests completed successfully; PostgreSQL migration/default checks completed successfully; isolated PostgreSQL dump/restore and Asset Service image build were still running at the last step poll.
- Exact-head Architecture and Virtual Try-On passed; Privacy Governance passed; Appearance tests passed and its PostgreSQL restore/image steps were still running; full container image matrix remained in progress.

The CI is not yet fully green. The Asset Service API tests ran in the hosted workflow; no local test run is claimed. The code-level lock behavior has not yet been exercised with concurrent transactions against PostgreSQL.

## Final observed CI state for code commit `35f6814085d259049bfa354a661ed8bf08036e62`

- Architecture Validation: success.
- Privacy Governance: success.
- Private Asset / Virtual Try-On: success, including Asset Service API/lifecycle tests, PostgreSQL migration/default verification, isolated PostgreSQL dump/restore and Asset Service container build.
- Appearance: success, including look-session/privacy tests, migration/isolated restore and private appearance image build.
- Full multi-service container image matrix: still in progress at the final poll, currently building the Vision Intelligence image; no failure observed.

The latest PR branch head also includes documentation-only ledger/evidence commits after the tested code commit. No application code or test changes were made after `35f6814085d259049bfa354a661ed8bf08036e62`. Exact latest-head CI is therefore still not fully closed until the remaining container matrix completes and the final branch SHA is checked.
