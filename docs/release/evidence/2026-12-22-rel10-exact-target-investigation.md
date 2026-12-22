# REL-10 exact PITR target investigation — 2026-12-22

**Disposition: provider metadata mismatch reproduced; REL-10 remains IN_PROGRESS. No gate pass is claimed.**

- Repository main observed: `399ba6c32df7292fa30ed73b2e78dd2113eaa3d5`
- Existing recovery PR: [#468](https://github.com/cirvannaco-png/Cirvanna-demo/pull/468)
- Code head before this evidence update: `1d6201d61b1d478ed675a9156c8723bae891bff6`
- Observation time: 2026-12-22 06:45 Africa/Nairobi (03:45 UTC)
- Provider: Neon Free project `twilight-leaf-50209271`, history retention 21,600 seconds, PostgreSQL 17.

## Exact-target provider check

A no-compute recovery branch was created from the staging default branch `br-empty-unit-bhpa7igy` with the explicit requested parent timestamp `2026-12-22T03:38:03Z`:

- Branch: `cirvanna-rel10-exact-pitr-check-2026-12-22-0338z`
- Branch ID: `br-raspy-butterfly-bh586ohg`
- Provider state: `ready`
- Provider parent LSN: `0/5F60788`
- Provider-reported parent timestamp: `2026-12-20T03:17:53Z`
- Provider creation time: `2026-12-22T03:45:28Z`
- Compute seconds: 0
- Active seconds: 0
- Written bytes: 0
- Data transfer bytes: 0

The provider-reported timestamp differs from the explicit request by approximately two days. This is a second independently reproduced discrepancy, following the 17 December drill. The returned metadata does not prove the requested point-in-time state. Do not interpret the returned timestamp as a harmless last-transaction timestamp without provider/WAL evidence.

The project branch inventory after this check contains 9 records against the Free-plan 10-branch allowance. One slot remains. No further recovery branch should be created until the timestamp/LSN semantics and the existing branches are reconciled. No compute endpoint was created, no SQL was run on this branch, and no database or application data was changed.

Neon's current documentation describes PITR as matching the selected timestamp to the corresponding LSN in shared WAL, and states that instant restore supports millisecond precision within the configured history window: https://neon.com/docs/postgres/backup-restore/branch-restore

## Workflow correction and exact-head CI

Hostile review of PR #468 found that the exact-second check was not receiving an explicit operator-selected timestamp from GitHub Actions. The script's default timestamp was therefore not a user-selected restore target.

The existing PR branch now:
- Requires `workflow_dispatch.inputs.restore_timestamp`.
- Passes that exact input to `REL10_PITR_TIMESTAMP`.
- Retains the script-level exact-second provider read-back check and fail-closed owner-policy gate.
- Adds an architecture regression assertion for the required input and environment binding.

Commits:
- `f4dc5bf62a0f60b5e3a72aeb62e3e0005b417cb5` — explicit dispatch timestamp binding.
- `1d6201d61b1d478ed675a9156c8723bae891bff6` — architecture regression test.

On code head `1d6201d61b1d478ed675a9156c8723bae891bff6`, hosted checks completed:
- Architecture: success.
- REL-10 contract: success.
- PostgreSQL LOGIN provisioning contract: success.
- Provider PITR job: skipped because the event was a pull request. This is not live provider validation.

No independent PR review is recorded. PR #468 remains open and unmerged.

## Application and backup recovery observations

Read-only Render inspection of the existing Cirvanna catalog service found:
- Service `cirvanna-catalog-staging-bpqz`, Free plan, Frankfurt.
- Source branch `main`; auto-deploy disabled.
- Latest live deploy commit: `3d6ed4d129bc8108f28a9ee6e14ea5be11156370`, from 2026-12-07.
- Environment variable key `CATALOG_DATABASE_URL` exists. Its value was not read or exposed, so whether it points at the isolated recovery branch is unknown.
- No Render service configuration or environment variable was changed.

The Supabase encrypted logical-backup workflow on main was skipped in run `50948123244`. Its live job requires repository variable `CIRVANNA_BACKUP_ENABLED=true` and the six repository secrets documented in `.github/workflows/cirvanna-supabase-backup.yml`. No real backup object or restore from the live project was verified in this run. Account-wide Cloudflare R2 usage was not available for a fresh zero-cost certification.

Previously recorded source/recovery comparisons cover 11 databases and 82 base tables, but only seven total rows were present. That is sparse parity, not meaningful populated commerce, payment, inventory, consent or deletion recovery evidence.

## Remaining REL-10 acceptance

1. Obtain Neon provider/WAL evidence explaining the requested timestamp versus returned parent timestamp/LSN; do not rerun or create more branches until this is resolved.
2. Verify meaningful data integrity across all 11 databases and 82 base tables using an approved, isolated representative staging dataset.
3. Prove application recovery against the isolated branch. The Render connection value is not visible through read-only inspection; no service change was made.
4. Exercise restart/rollback, traffic reversal, schema compatibility, authenticated recovery/deletion and critical-path checks.
5. Establish private centralized telemetry, test alert delivery, name operators/on-call/incident commander and independent approver, and measure RPO/RTO.
6. Obtain independent recovery/security review of the exact candidate and provider evidence.

**Gate decision:** REL-10 remains `in_progress`; `verified_commit` remains null. This document records a failed/unverified provider target check and code-level workflow hardening only. It does not establish operational recovery acceptance.
