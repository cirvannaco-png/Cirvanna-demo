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

## Fresh exact row-count and migration verification — 2026-12-07

A second read-only provider pass queried every base table on both the source and isolated restore branches using exact `COUNT(*)` queries. The two branches had the same 82 base tables across all 11 databases, and all 82 per-table counts matched. The aggregate count across those tables was 7 rows on each branch. The row distribution included empty application tables; this is parity evidence, not evidence that production-like business workflows or order/payment/inventory invariants have been exercised.

The current migration revision rows matched on source and restore:
- `cirvanna_catalog.public.alembic_version`: `20261104_0002`
- `cirvanna_cil.public.alembic_version`: `20261120_0006`
- `cirvanna_commerce.public.alembic_version`: `20261121_0016`

## Audit immutability and privilege inspection — read-only

On the source Commerce database and isolated restore:
- `public.commerce_cal_purchase_audits` is owned by `cirvanna_commerce_schema_owner`, not `cirvanna_commerce_runtime`.
- Both UPDATE/DELETE and TRUNCATE rejection triggers are enabled and invoke `commerce_cal_purchase_audits_reject_mutation()`, which raises SQLSTATE `55000`.
- `cirvanna_commerce_runtime` is not the table owner, has UPDATE and DELETE privileges, and has no TRUNCATE privilege.
- `cirvanna_commerce_audit_probe` is a LOGIN role with TRUNCATE privilege but no UPDATE/DELETE privilege on this table. Its purpose and operational isolation still require explicit disposition.
- `cirvanna_commerce_schema_owner` is a LOGIN role with table ownership authority and must remain unavailable to application services.
- No role grants, memberships, credentials, trigger definitions, or schema objects were changed.

## Controlled negative mutation tests — isolated restore only

After explicit owner consent, three guarded negative attempts were run only against Neon branch `br-late-sun-bhwzoy9y` (`cirvanna-rel03-restore-2026-12-06`), database `cirvanna_commerce`. The branch was confirmed `ready`, non-default, and restored from the recorded snapshot. The tool-reported `current_user` and `current_role` were checked for each test identity before relying on its result.

- As `cirvanna_commerce_runtime`, a no-op UPDATE targeted the existing audit row. The immutable-table trigger rejected it with SQLSTATE `55000`.
- As `cirvanna_commerce_runtime`, DELETE targeted the existing audit row. The immutable-table trigger rejected it with SQLSTATE `55000`.
- As `cirvanna_commerce_audit_probe`, TRUNCATE targeted the audit table. The statement-level immutable-table trigger rejected it with SQLSTATE `55000`.

Each statement was wrapped in a PL/pgSQL nested exception block that accepted only SQLSTATE `55000`; if the trigger did not reject the operation, the test raised a failure exception. The expected rejection was caught within the subtransaction, so no data change was committed.

Post-test verification:
- Restored audit table row count remained 1.
- The MD5 fingerprint of the restored audit row matched the source branch fingerprint exactly: `a4f54801f954661ac3705b08ebeb0ca5`.
- The source branch was queried only for comparison and was not mutated.
- The runtime role's TRUNCATE remains denied by privilege; the audit-probe TRUNCATE privilege remains present and has not been revoked. These tests prove trigger rejection for the tested operations, not that the audit-probe privilege is an acceptable permanent design.

## Outstanding acceptance requirements

- Decide and record the least-privilege disposition of `cirvanna_commerce_audit_probe`; do not silently retain its TRUNCATE grant as a permanent runtime capability.
- Exercise order/payment/inventory business invariants and immutable CAL receipt behavior across the relevant service boundaries.
- Verify the approved shared PostgreSQL identity-learning migration and Supabase staging migration state.
- Complete encrypted provider backup restore and provider-backed application/service recovery.
- Obtain independent database/reliability review and named owner approval.

## Safety boundary

Provider catalog/schema/count/fingerprint checks were read-only. The only attempted SQL mutations were the three explicitly authorized, trigger-rejected negative tests on the isolated restored branch; their exception handlers rolled back the attempted operations and post-test fingerprint verification matched the source. No source or production database mutation, role/credential change, branch finalization, traffic switch, deployment, or paid provisioning was performed.

## Gate state

REL-03 remains IN_PROGRESS / STAGING-SCHEMA-PARITY-VERIFIED-WITH-NEGATIVE-TESTS. `verified_commit` remains null. Production acceptance remains blocked until all original gate criteria and independent review are satisfied.
