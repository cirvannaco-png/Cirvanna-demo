# REL-10 staging PITR drill — 2026-12-17

**Disposition: PROVIDER BRANCH CREATED; HISTORICAL RESTORE TARGET NOT YET VERIFIED. No release-gate pass is claimed.**

- Repository: `cirvanna-catalog-staging`
- Neon project: `twilight-leaf-50209271`
- Plan observed: `free_v3` ($0/month)
- Region: `aws-eu-central-1`
- Source/default branch: `main` / `br-empty-unit-bhpa7igy`
- Requested PITR timestamp: `2026-12-17T04:45:00Z`
- Execution time: `2026-12-17T04:53:16Z` (07:53:16 EAT)

## 1. Cost and capacity guard

Before execution, Neon reported:
- Free plan, 10 branch allowance; 7 branch records present before the drill.
- Six-hour history retention.
- Project logical size: approximately 113.5 MB, below the 1 GB Free project limit.
- No paid plan, billing upgrade, paid snapshot or paid compute was selected.

The PITR branch was created with `no_compute=true`. A 0.25-CU read-write endpoint was subsequently created only for read-only validation and suspended immediately after the queries. The project usage read-back returned 6,026 compute seconds, 23,472 active seconds, 0 written bytes and 762,827 transfer bytes; these project totals were unchanged from the pre-drill read. Neon Free is $0/month and does not bill overages; reaching limits suspends/restricts service rather than charging overages. This is not an invoice/balance verification.

Official pricing/limits references:
- https://neon.com/docs/introduction/plans
- https://github.com/neondatabase/website/blob/main/content/faqs/free-plan-limits-and-quotas.md

## 2. Provider-issued recovery branch

Neon accepted the requested `parent_timestamp` and created:
- Branch: `cirvanna-rel10-pitr-2026-12-17-0445z`
- Branch ID: `br-round-tooth-bhof5zcc`
- Parent: `br-empty-unit-bhpa7igy`
- Provider-reported parent LSN: `0/5E6BEE8`
- Provider-reported `parent_timestamp`: `2026-12-15T05:42:22Z`
- State: `ready`
- Compute on branch at creation: 0 seconds
- Written bytes at creation: 0
- Data transfer at creation: 0
- No default-branch replacement or production mutation.

**Important discrepancy:** the requested restore timestamp was 2026-12-17T04:45:00Z, while Neon returned a parent_timestamp of 2026-12-15T05:42:22Z. This may reflect the latest committed source transaction before the requested time, but that interpretation has not been independently established. Therefore this drill does not yet prove that the requested historical PITR target was honored. The branch must not be represented as a verified point-in-time restore until Neon metadata/WAL evidence resolves this discrepancy.

## 3. Isolated database verification

A 0.25-CU read-write endpoint (`ep-nameless-butterfly-bhzngpne`) was created on the isolated branch, used for read-only SELECT/catalog inspection, and suspended at `2026-12-17T04:53:56Z`.

For database `cirvanna_catalog`, source and recovery returned:
- Migration version: `20261104_0002` on both.
- `catalog_products`: 0 rows on both.
- `catalog_product_variants`: 0 rows on both.
- `catalog_product_versions`: 0 rows on both.
- The inspected public schema/table/index structure matched.

The project exposes 11 databases, but this drill did not compare all 11 databases or all 82 base tables. It did not validate populated orders, payments, inventory, consent, deletion or other business records. The database is sparse; zero-row parity is not meaningful business-data integrity proof.

The endpoint was suspended after validation. No database writes, migrations, application connection changes, rollback, production deployment or live payment occurred.

## 4. Remaining REL-10 acceptance

1. Resolve the requested PITR timestamp vs provider-reported parent timestamp and establish exact WAL target provenance.
2. Compare schemas and exact row counts across all 11 databases / 82 base tables.
3. Validate representative business data and integrity invariants; current empty commerce tables prevent this.
4. Exercise isolated Render application recovery and readiness against this branch; not performed because no Render runtime connection was changed.
5. Exercise restart, rollback, authenticated recovery/deletion, alert acknowledgement and measure RPO/RTO.
6. Obtain independent recovery/security review.

**Result:** real Neon provider branch creation and limited isolated catalog inspection are verified. Historical target fidelity, full database restore integrity and application recovery remain unverified. REL-10 stays IN_PROGRESS; no verified_commit is assigned.
