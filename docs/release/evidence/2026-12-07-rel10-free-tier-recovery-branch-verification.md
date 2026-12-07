# REL-10 free-tier recovery branch verification — 2026-12-07

**Disposition: PARTIAL / BLOCKED. No release-gate pass is claimed.**  
**Repository:** `cirvanna-catalog-staging`  
**Code main SHA observed:** `a4fc011ead2565a4e3126bef2d5d6da405b41766`  
**Provider:** Neon project `twilight-leaf-50209271`, AWS `eu-central-1`, PostgreSQL 17, plan `free_v3`.  
**Execution window:** 2026-12-07 05:45–05:50 UTC.

## 1. Zero-cost recovery branch created

A new isolated child branch was created from the current Neon default branch without replacing or mutating the default branch:

- Source: `main` / `br-empty-unit-bhpa7igy`
- Recovery branch: `cirvanna-rel10-recovery-point-2026-12-07` / `br-flat-sound-bhphf1fd`
- Parent LSN: `0/5A3F348`
- Parent timestamp: `2026-12-07T05:45:43Z`
- Created: `2026-12-07T05:46:15Z`
- State: `ready`
- Compute time on the new branch: `0` seconds
- Written bytes on the new branch: `0`

This is a fresh copy-on-write branch recovery point at the source branch's current head. It is **not** a manual snapshot and is **not** a historical point-in-time restore. No existing REL-03 snapshot was reused or credited to REL-10.

Live provider inventory after creation: six branches out of the Free plan's ten-branch allowance; one manual snapshot remains, `snap-sweet-silence-bhx5udex`, owned by the REL-03 exercise. Project usage counters showed no increase in compute time or written bytes attributable to the new REL-10 branch. No paid plan, paid compute, snapshot, or other billable resource was provisioned. No invoice/balance API was available, so this record does not certify the account's invoice balance.

Neon's documented Free plan includes 10 branches per project, 100 CU-hours, and 0.5 GB storage. Child branches are copy-on-write clones; their storage charge is based on changes written after branch creation. The new branch currently has zero written bytes and zero compute time. References:
- https://neon.com/docs/introduction/plans
- https://neon.com/docs/manage/branches
- https://neon.com/docs/postgres/backup-restore/history-window

## 2. Isolated database parity verification

The source and recovery branches each expose the same 11 databases. Read-only queries compared every non-system base table's exact row count. Neon schema comparison returned an empty diff for every database.

| Database | Base tables | Row-count parity |
|---|---:|---|
| cirvanna_appearance | 4 | exact |
| cirvanna_asset | 1 | exact |
| cirvanna_catalog | 4 | exact |
| cirvanna_cil | 8 | exact |
| cirvanna_commerce | 30 | exact |
| cirvanna_cultural_identity | 3 | exact |
| cirvanna_decision_audit | 8 | exact |
| cirvanna_decision_receipts | 8 | exact |
| cirvanna_npl | 4 | exact |
| cirvanna_privacy_governance | 4 | exact |
| cirvanna_wardrobe | 8 | exact |
| **Total** | **82** | **82/82 exact** |

- All 11 database schema comparisons returned no differences.
- All 82 base tables returned matching exact row counts between source and recovery branches.
- The data inspected is sparse: 7 rows total across the queried base tables. Commerce order, order-item, charge, payment-webhook, inventory-movement, stock-reservation and variant tables are empty; the CAL purchase-audit table has one row. Privacy Governance consent, audit, rights-case and policy tables are empty.
- Therefore this establishes branch clone/schema/row-count parity, **not** full business-data reconciliation. There are no populated staging orders/payments/inventory or consent/deletion records with which to prove those business invariants.

All database operations in this verification were read-only. No application rows were inserted, updated, or deleted.

## 3. Application recovery inspection — mainline healthy; isolated-branch test pending

The original Render service was found on an old integration branch. That deployment configuration was corrected through a reviewed Free-plan Blueprint update; no second service was created.

Current service state:
- Service: `cirvanna-catalog-staging-bpqz` / `srv-dc46g7ijnfac73bm8g5g`
- Plan/region: Free / Frankfurt
- Source branch: `main`
- Auto-deploy: disabled
- Health path: `/ready`
- Latest verified live deployment: `dep-dcb4pdgjo6nc73de51jg`
- Deployed commit: `3d6ed4d129bc8108f28a9ee6e14ea5be11156370`
- `CATALOG_AUTO_CREATE_SCHEMA=false` was explicitly set; existing database and service tokens were preserved.
- Render reports the deployment as `live`; internal `GET /ready` checks repeatedly returned HTTP 200.
- GitHub Actions readiness run `47761333773` passed. Its external probe received HTTP 200 and the production-safe response `{"status":"ready","service":"catalog-service"}`.

Production mode intentionally redacts database, schema, migration and authentication diagnostics from the public readiness response. The application readiness implementation checks database connectivity, required schema, authentication configuration and migration state before returning ready; the public response does not disclose those internal details.

**Important boundary:** the Render service is currently connected to the default Neon `main` database branch, not the isolated REL-10 recovery branch. The cross-connector safety boundary blocked transferring the runtime database connection string into Render. No connection string or password was exposed in chat, and no attempt was made to bypass that control. Therefore application recovery against the isolated branch is not yet proven. The safe next step is to set `CATALOG_DATABASE_URL` directly in the Render dashboard to the connection string for Neon branch `br-flat-sound-bhphf1fd`, database `cirvanna_catalog`, role `cirvanna_catalog_runtime`; do not use the owner role or paste the credential into chat. After the readiness drill, restore the value to the default branch's runtime-role connection string.

No traffic rollback, immutable image-digest rollback, production deployment, or production database mutation was performed.

## 4. Supabase identity/twin database recovery inspection — blocked by Free-plan capability

The approved Supabase staging project was rechecked independently:

- Organization: `jxqdiqnuqougxgfpmzee`, plan `free`
- Project: `cirvanna-staging` / `opmfudcofezmatqqsfho`
- Region: `eu-central-1`; status: `ACTIVE_HEALTHY`; PostgreSQL 17.12
- Supabase development branch inventory: zero branches
- Applied repository migrations: 23, latest `20261125170001`
- Private application schemas: 16 tables across `auth_private`, `identity_private` and `twin_private`; all 16 have RLS enabled
- Application-owned rows in those 16 private tables: zero

The Supabase organization has no automatic daily backups, PITR, or database branching on its current Free plan. Supabase's own documentation confirms that Free projects have no automatic backups and recommends manual logical exports with the Supabase CLI; daily backups require Pro or above, while PITR is a paid add-on. References:
- https://supabase.com/kb/faqs/platform/free-plan-backups
- https://supabase.com/docs/guides/platform/backups
- https://supabase.com/pricing

No Supabase branch was created because the connected branch operation can incur hourly compute and other usage charges, and the user has prohibited expenses. No project restore was initiated. The connected Supabase actions do not expose a downloadable logical backup artifact or a safe restore-to-new-project operation on this Free project. A CLI `db dump` to an independently controlled off-site destination remains a possible no-plan-upgrade path, but it requires an authorized database connection credential and a durable off-site destination; neither was available through the connected actions in this run.

The 23 migrations and RLS metadata prove current schema state only. They do not prove a backup exists, a restore works, or application/business data can be recovered. With all 16 private application tables empty, there are no live identity, consent, age-evidence, twin, or deletion records to reconcile in this staging database.

## 5. Historical PITR workflow result

A fail-closed historical restore workflow was merged to `main`:
- Workflow: `.github/workflows/rel10-neon-pitr-recovery.yml`
- It creates a child branch with `parent_timestamp` five minutes before the run, omits compute endpoints, checks the six-hour history window, enforces the ten-branch Free-plan cap, and reuses a run-scoped branch on retry.
- The PR contract suite passed locally and the Architecture Validation run passed.
- Post-merge workflow run `47760590823` failed before making a Neon API request because the repository Actions secret `NEON_API_KEY` is absent. The logs show the missing-secret guard exited before provider traffic.
- Consequently, no historical PITR branch was created; Neon branch count remains six. The current-head recovery clone in section 1 is not credited as a historical restore.

## 6. Updated REL-10 acceptance blockers

1. Add a project-scoped Neon API key as the GitHub Actions secret `NEON_API_KEY`; rerun the fail-closed workflow and verify a historical PITR branch, parent timestamp/LSN, restore duration and six-hour-window eligibility.
2. Configure the existing Render service's `CATALOG_DATABASE_URL` directly in Render to use the isolated Neon recovery branch and least-privilege `cirvanna_catalog_runtime` role; verify `/ready` on that branch, then restore the default-branch connection string.
3. Exercise controlled traffic rollback to a last-known-good immutable image digest; record candidate/rollback SHAs, image digests, schema compatibility, traffic-switch reference, post-rollback checks, and measured RTO/RPO.
4. Reconcile populated Commerce payment/order/inventory and Privacy Governance consent/revocation/deletion events against authoritative provider events. Current staging data is too sparse: only seven rows across the 82 Neon base tables, and all 16 Supabase private application tables are empty.
5. Configure private central metrics, structured logs and traces for the complete service graph; test real alert delivery and named on-call acknowledgement.
6. Record named incident commander, service operators and an independent approver. The repository owner is the approved recovery owner but cannot independently approve their own rollback evidence.
7. Exercise dependency timeout/provider outage, incident containment, support/refund/returns and fulfilment escalation procedures.
8. Establish repeatable cross-provider recovery for Supabase. The current Supabase Free organization has no automatic backups, PITR or branching; a manual CLI logical dump remains possible only after an authorized database credential and durable off-site destination are configured.

**Gate decision: REL-10 remains BLOCKED.** The Neon current-head recovery clone has verified schema/row-count parity, and the catalog service is live on `main` with a passing production-safe readiness probe. Neither a historical PITR restore nor application recovery against the isolated clone has been demonstrated. RPO 15 minutes and RTO 1 hour remain approved objectives, not measured results. No acceptance criterion has been lowered.
