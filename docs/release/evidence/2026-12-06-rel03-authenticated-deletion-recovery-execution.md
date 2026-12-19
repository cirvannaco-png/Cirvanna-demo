# REL-03 authenticated deletion and recovery execution record — 2026-12-06

**Status:** IN PROGRESS; acceptance remains blocked.  
**Repository base at branch creation:** `bedb3460606bd46b694cb6cb3e96cd5d891d005a`  
**Scope:** Cirvanna staging only. No Midas resources used.

## 1. Authenticated deletion processing — blocked at runtime identity

Supabase staging project `cirvanna-staging` (`opmfudcofezmatqqsfho`) is ACTIVE_HEALTHY in `eu-central-1`, PostgreSQL 17.12. Its migration history contains 23 applied migrations through `20261125170001`.

The application tables are in private schemas, not `public`: 2 tables in `auth_private`, 12 in `identity_private`, and 2 in `twin_private`. The public-schema table listing is empty; this is not evidence that the database itself is empty.

Live metadata checks found:
- `identity_private.identity_tal_deletion_receipts`: 0 rows.
- `twin_private.twin_registry_deletion_outbox`: 0 rows.
- `identity_private.identity_consent_revocation_outbox`: 0 rows.
- `identity_private.identity_cil_provider_consent_revocation_outbox`: 0 rows.
- RLS policies exist for the deletion/revocation tables and are bound to the corresponding `identity_learning_service` or `twin_registry_service` role.
- The application/service privilege groups remain NOLOGIN. The three dedicated runtime LOGIN principals are absent.
- Supabase Edge Functions inventory returned no deployed functions.

Therefore no authenticated deletion worker can be demonstrated as running. No deletion request was submitted, no user data was deleted, and no outbox row was fabricated. The existing PR #389 adds a hard-bound staging target/TLS wrapper and NOLOGIN-first credential provisioning procedure, but its only recorded review is a repository-owner COMMENTED technical note, not an independent security approval. Its procedure has not been executed against staging.

## 2. Recovery point and isolated restore

Dedicated Neon project: `cirvanna-catalog-staging` (`twilight-leaf-50209271`), AWS Frankfurt, PostgreSQL 17.

Existing recovery snapshot:
- Snapshot: `snap-sweet-silence-bhx5udex`
- Created: `2026-12-06T19:04:28Z`
- Source: default branch `br-empty-unit-bhpa7igy`
- Existing isolated restored branch: `br-late-sun-bhwzoy9y`
- Provider metadata: `restore_status=restored`, `restored_from=snap-sweet-silence-bhx5udex`, `restored_as=br-empty-unit-bhpa7igy`
- The restored branch is READY and was not finalized over the default branch.

A fresh branch copy of the current default branch was also created as an additional recovery point:
- Branch: `br-aged-shape-bhev6ajh`
- Name: `cirvanna-rel03-pre-deletion-recovery-2026-12-06`
- Parent LSN: `0/59EC2E8`
- Parent timestamp: `2026-12-06T20:27:05Z`
- State: READY; protected=false.

Provider limitations encountered:
- A second manual snapshot request was rejected with `snapshots limit exceeded`; the existing snapshot was preserved.
- An attempt to protect the fresh branch was rejected because protected branches are not available on the current Neon plan.
- A second isolated restore branch request was rejected with `root branches limit exceeded`; the already-restored branch was preserved and used for verification.
- No restore was finalized, no default branch was replaced, and no source database was modified.

The fresh branch is a copy-on-write recovery point, not a substitute for an encrypted retained backup. The snapshot quota and branch limits remain unresolved.

## 3. Data-integrity comparison completed in this session

Source default branch and the existing restored branch were queried independently.

| Database | Source tables | Restored tables | Exact row counts |
|---|---:|---:|---|
| `cirvanna_catalog` | 4 | 4 | Match across all 4 |
| `cirvanna_commerce` | 30 | 30 | Match across all 30 |

Catalog: each branch has one `alembic_version` row; product, variant and product-version tables each have zero rows.

Commerce: each branch has one `alembic_version` row and one `commerce_cal_purchase_audits` row; the other 28 tables each have zero rows.

This verifies exact row-count parity for these 34 tables, not populated order/payment/inventory recovery. Business-data invariants cannot be certified from empty staging order, payment and inventory tables. The previous restore-drill evidence in `2026-11-26-neon-snapshot-restore-drill.md` and the existing #388 evidence record additional structural/transaction checks; those are not a substitute for live service recovery.

## 4. Application recovery — not verified

The Cirvanna Render workspace contains one Cirvanna service:
- `cirvanna-catalog-staging-bpqz` (`srv-dc46g7ijnfac73bm8g5g`)
- Region: Frankfurt; plan: Free.
- Configured branch: `integration/private-identity-age-evidence-2026-11-25`.
- Auto-deploy: disabled.
- Latest live deployment: `955c7d563144af2c40783992ae55d32221cc0606`, from November 2026.
- The service environment exposes key names for Catalog database and service tokens, but secret values are intentionally not readable through the audit.
- No deployed Identity Learning, Twin Registry or BFF Auth service was found in the Cirvanna workspace.
- No Render log records were returned for the inspected 2026-12-06 19:30–20:30 UTC interval.

The deployed Catalog service has not been pointed at the isolated restore branch. Its health/recovery against that branch, the private Identity/Twin services, authenticated deletion processing, and end-to-end application recovery remain unverified. No environment secret was changed and no service was redeployed.

## 5. Branch and PR reconciliation

A live paginated GitHub API inventory returned **390 unique remote branch names** (100 + 100 + 100 + 90; final page empty). The current `main` ref at branch creation was `bedb3460606bd46b694cb6cb3e96cd5d891d005a`; GitHub reports `main` is not protected.

The canonical release ledger on main still records incomplete commit-level reconciliation: 96 pending branch commit sets and 103 closed-unmerged PR commit sets remain to be enumerated. The live branch-name count is not commit-level reconciliation.

Related open PRs remain unqualified:
- #388: no review recorded; stale base and non-mergeable state.
- #389: repository-owner COMMENTED technical review only; no independent APPROVED security review; managed staging provisioning not executed.
- #396: no independent review recorded; recovery automation remains policy-gated.

No independent APPROVED review was found for these workstreams. No qualifying PR was merged in this execution. No branch was deleted and no force-push was performed.

## 6. Required blockers before REL-03 can pass

1. Obtain independent security/database review of the exact provisioning and deletion-processing implementation.
2. Execute the reviewed, target-bound provisioning procedure against the exact Cirvanna Supabase staging project using the approved secret manager; verify each non-owner, non-BYPASSRLS runtime LOGIN.
3. Bind service-specific credentials to deployed Identity Learning, Twin Registry and BFF Auth services; verify positive and negative cross-schema access.
4. Deploy and exercise the authenticated deletion/revocation workers with synthetic test subjects, including retries, idempotency, terminal-state handling and receipt verification. Confirm no real subject data is touched by tests.
5. Resolve Neon snapshot quota/retention and protected-branch limitations; retain a provider-supported encrypted recovery point.
6. Restore to an isolated clean database and verify all 11 databases, all table row counts, migration revisions, constraints, indexes, triggers, order/payment/inventory invariants and CAL audit immutability.
7. Point an isolated staging application deployment at the restored database and verify readiness plus identity, consent, deletion, catalog, commerce, payment-reconciliation and audit journeys.
8. Record measured RPO/RTO and obtain independent acceptance against the approved recovery objectives.

**Acceptance boundary:** This record documents real staging observations and bounded recovery work. It does not pass REL-03 or REL-10, does not certify production recovery, and does not authorize production mutation or release.


## 7. Fresh isolated recovery-branch copy

After the first branch-limit rejection, a child branch was successfully created from the fresh recovery point:
- Fresh recovery branch: `br-aged-shape-bhev6ajh` (READY).
- Isolated child copy: `br-hidden-silence-bhqe8v8l` (READY), parent `br-aged-shape-bhev6ajh`.
- The isolated child was queried independently in Catalog and Commerce.
- Exact row counts matched its fresh recovery parent across all 4 Catalog tables and all 30 Commerce tables.

This child branch provides a fresh isolated copy-on-write restore target without replacing the default branch. It is not a second manual snapshot and is not protected; the current Neon plan rejects protected-branch configuration. The previous snapshot-backed restore branch remains separate and unchanged.

## 8. Staging application connection attempt

The isolated child contains the least-privilege `cirvanna_catalog_runtime` LOGIN role (LOGIN enabled; SUPERUSER, CREATEDB, CREATEROLE, REPLICATION and BYPASSRLS disabled). Main and isolated branches both expose that role.

An attempt to inject the branch-specific runtime connection URI into the existing Render Catalog staging service was blocked by the platform's safety checks before any environment update or deployment was accepted. No secret was changed and no deployment was started. Application recovery against the isolated branch therefore remains unverified. The existing Render service still tracks the November integration branch with auto-deploy disabled.


### Live PR inventory cross-check

The current GitHub API open-PR inventory contains 9 PRs: #365, #388, #389, #390, #394, #395, #396, #397 and #403. The mainline release-gates snapshot observed at `2026-12-06T20:27:13Z` records 4 open PRs and 374 remote branches. The live inventory now has 390 unique remote branches and 9 open PRs. The release snapshot/register therefore requires a refresh before it can be treated as the current complete branch/PR inventory. The existing 96 pending branch commit-set and 103 closed-unmerged PR commit-set enumerations remain incomplete.
