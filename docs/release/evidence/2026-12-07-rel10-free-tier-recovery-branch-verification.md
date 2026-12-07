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

## 3. Application recovery inspection — not accepted

The only Cirvanna Render service returned by the connected Cirvanna workspace is:

- Service: `cirvanna-catalog-staging-bpqz` / `srv-dc46g7ijnfac73bm8g5g`
- Plan/region: Free / Frankfurt
- Configured source branch: `integration/private-identity-age-evidence-2026-11-25`, not `main`
- Auto-deploy: disabled
- Latest live deployment: `955c7d563144af2c40783992ae55d32221cc0606`, created 2026-11-26
- Health path: `/ready`
- Ingress allowlist: `0.0.0.0/0`

The deployment is reported as live and the service is not suspended, but the connected Render metrics query returned no datapoints for HTTP request count, HTTP latency or instance count. The event query and log query returned no records. These results do not establish a successful readiness probe or a working application-to-recovery-database connection. The service's configured database URL variable exists, but its secret value was not read or disclosed; it was not changed.

No traffic switch, application deployment, service configuration change, database connection rebind, or rollback was performed. The connected Render controls do not expose a safe source-branch mutation for this existing service. The application recovery and rollback portions of REL-10 therefore remain unverified.

## 4. Approved targets versus measured results

The owner-approved REL-02 recovery policy records RPO = 15 minutes and RTO = 1 hour, with the founder/repository owner as recovery owner and the Cirvanna workspace owner contact as the alert recipient. Those values are approved objectives, not measured outcomes.

The current Neon project retains a six-hour history window. No historical PITR restore was executed in this run, so neither the 15-minute RPO nor one-hour RTO has been demonstrated. No alert was delivered or acknowledged, no named incident commander/on-call operator was evidenced, and no independent approver reviewed an incident or rollback record.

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

## 5. Remaining REL-10 acceptance blockers

1. Execute a genuine historical PITR restore from a timestamp/LSN inside the configured history window into a fresh isolated branch, then record the restore duration and observed data-loss interval.
2. Verify application recovery on the exact approved candidate commit, connected to the isolated recovery database, with authenticated readiness and critical-path checks.
3. Exercise a controlled traffic rollback to the last-known-good immutable image digests; record candidate/rollback SHAs, service image digests, schema compatibility, traffic-switch reference, post-rollback checks, and measured RTO/RPO.
4. Reconcile populated Commerce payment/order/inventory and Privacy Governance consent/revocation/deletion events against authoritative provider events. Current staging rows are insufficient.
5. Configure private central metrics, structured logs and traces for the complete service graph; test a real alert delivery and named on-call acknowledgement.
6. Record named incident commander, service operators, and an independent approver. The repository owner is the approved recovery owner, but cannot serve as the independent approver for their own rollback evidence.
7. Exercise dependency timeout/provider outage, incident containment, support/refund/returns and fulfilment escalation procedures.
8. Establish a repeatable recovery policy that stays within the no-cost boundary. The native automatic snapshot schedule is unavailable on this Neon project; the existing REL-03 manual snapshot is not a substitute for a REL-10 schedule or a fresh REL-10 snapshot.

**Gate decision: REL-10 remains BLOCKED.** The branch-level recovery point and 82-table parity verification are useful partial evidence, but they do not satisfy historical PITR, application recovery, operational alerting, rollback exercise, populated business reconciliation, or independent approval. No acceptance criterion has been lowered.
