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
