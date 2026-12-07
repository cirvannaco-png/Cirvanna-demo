# REL-03 staging schema parity promotion — 2026-12-07

## Decision

Promote REL-03 from BLOCKED to IN_PROGRESS. This is a staging-backed implementation/verification milestone only. It is not acceptance and does not certify production recovery.

## Provider target and branch identity

- Neon project: `cirvanna-catalog-staging` (`twilight-leaf-50209271`), AWS eu-central-1, PostgreSQL 17.
- Current default/source branch: `main` (`br-empty-unit-bhpa7igy`), confirmed as default and ready.
- Existing isolated restored branch: `cirvanna-rel03-restore-2026-12-06` (`br-late-sun-bhwzoy9y`), confirmed ready and restored from `snap-sweet-silence-bhx5udex`.
- Source branch was not modified or replaced.

## Fresh read-only provider verification

Using Neon branch/database catalog operations in read-only mode:

- Both source and restored branches expose the same 11 application databases:
  `cirvanna_appearance`, `cirvanna_asset`, `cirvanna_catalog`, `cirvanna_cil`, `cirvanna_commerce`, `cirvanna_cultural_identity`, `cirvanna_decision_audit`, `cirvanna_decision_receipts`, `cirvanna_npl`, `cirvanna_privacy_governance`, and `cirvanna_wardrobe`.
- Schema comparison was run independently for each of the 11 databases against the current default branch.
- All 11 schema comparisons returned an empty diff.
- Both branches were reported ready. The restored branch remains non-default and isolated.

## Prior restore evidence retained

`docs/release/evidence/2026-11-26-neon-snapshot-restore-drill.md` documents an earlier staging restore with 11 databases, exact row-count parity for 82 tables, validated constraints/foreign keys, matching migration revisions, and immutable Commerce audit guard tests. The 2026-12-06 REL-03 restore evidence also records exact row-count parity for 82 tables and validation of 301 constraints and 46 foreign keys. Those earlier results are cited as prior evidence, not represented as rerun in this session.

## Outstanding acceptance requirements

- Re-run exact row-count, order/payment/inventory invariants and migration revision checks on the current candidate and isolated restore.
- Verify the approved shared PostgreSQL identity-learning migration and Supabase staging migration state.
- Verify distinct schema-owner and runtime credentials, including runtime inability to update/delete/truncate immutable audit records on the current restored branch.
- Complete encrypted backup restore and provider-backed service recovery tests.
- Obtain independent database/reliability review and named owner approval.

## Safety boundary

All provider checks in this promotion were read-only. No SQL mutation, database provisioning, branch finalization, traffic switch, deployment, secret write, or production operation was performed.

## Gate state

REL-03 is IN_PROGRESS / STAGING-SCHEMA-PARITY-VERIFIED. `verified_commit` remains null. Production acceptance remains blocked until all original gate criteria and independent review are satisfied.


## Fresh exact row-count and migration verification — 2026-12-07

A second read-only provider pass queried every base table on both the source and isolated restore branches using exact `COUNT(*)` queries. The two branches had the same 82 base tables across all 11 databases, and all 82 per-table counts matched. The aggregate count across those tables was 7 rows on each branch. The row distribution included empty application tables; this is parity evidence, not evidence that production-like business workflows or order/payment/inventory invariants have been exercised.

The current migration revision rows matched on source and restore:
- `cirvanna_catalog.public.alembic_version`: `20261104_0002`
- `cirvanna_cil.public.alembic_version`: `20261120_0006`
- `cirvanna_commerce.public.alembic_version`: `20261121_0016`

## Audit immutability and privilege inspection — read-only

On the source Commerce database:
- `commerce_cal_purchase_audits` is owned by `cirvanna_commerce_schema_owner`, not `cirvanna_commerce_runtime`.
- Both UPDATE/DELETE and TRUNCATE rejection triggers are enabled and invoke `commerce_cal_purchase_audits_reject_mutation()`.
- The runtime role is not the table owner and has no TRUNCATE privilege. It does have UPDATE and DELETE table privileges, so the trigger enforcement must be verified with real runtime-role negative attempts before acceptance.
- A separate LOGIN role, `cirvanna_commerce_audit_probe`, currently has TRUNCATE privilege on the audit table. Its purpose and permitted use must be confirmed and its privilege removed or tightly contained if it is not an explicitly isolated test principal. The schema-owner LOGIN role also has owner-level authority and must remain unavailable to application services.
- No UPDATE, DELETE, or TRUNCATE attempt was executed in this pass. No data or schema was changed.

## Acceptance impact

This fresh evidence upgrades the current row-count and migration-revision checks from prior-only evidence to current source/restore verification. It does **not** complete REL-03: order/payment/inventory business invariants, identity-learning/Supabase migration qualification, runtime negative mutation tests, audit-probe privilege disposition, encrypted provider backup/restore, service recovery, and independent database/reliability approval remain outstanding. `verified_commit` remains null.
