# REL-10 staging recovery readiness audit — 2026-12-05

**Classification:** BLOCKED. This is a read-only provider-state audit, not a backup, restore, rollback, or incident-exercise certification.
**Repository main observed:** `39cf322024b649ee370eadf064a5e6270a018332`.
**Provider:** Neon project `cirvanna-catalog-staging` (`twilight-leaf-50209271`), AWS eu-central-1, PostgreSQL 17.
**Audit time:** 2026-12-05 19:58 Africa/Nairobi (2026-12-05T16:58Z).

## Verified provider observations

- Project plan is `free_v3`; current branch logical-size limit is 1 GiB.
- Project point-in-time history retention is 21,600 seconds (6 hours).
- The default branch is `main` (`br-empty-unit-bhpa7igy`), state `ready`, not protected.
- The only other branch returned is `cirvanna-staging-restore-drill-2026-11-26` (`br-damp-firefly-bhc4lboy`), state `ready`, restored from `snap-lingering-hat-bhgnln33`.
- The provider returned an empty snapshot inventory at audit time.
- The default branch's automatic snapshot schedule is empty.
- The previous 2026-11-26 drill record says its manual snapshot expired at `2026-12-03T00:00:00Z`; that snapshot is not present in the current snapshot inventory.
- A read-only branch description confirms the default branch currently exposes the Cirvanna database set, including Catalog, Commerce, Privacy Governance, Asset, Wardrobe, NPL, CIL and decision stores. This is structural evidence only; it is not row-level business invariant validation.

## Operational consequence

There is currently no provider-listed snapshot available to restore from and no scheduled snapshot policy configured on this staging project. The historical 2026-11-26 restore branch is not a substitute for a current backup: it is a restored branch from the expired snapshot and has not been revalidated against a fresh recovery point.

The project is on a free plan. Enabling scheduled snapshots or creating a fresh manual snapshot may consume plan storage/usage and therefore requires the owner's explicit confirmation of retention/frequency and acceptable usage before changing provider configuration. No snapshot, schedule, branch, database row, endpoint or project setting was changed during this audit.

## REL-10 acceptance still missing

1. Approved backup schedule, retention class, recovery owner, RPO and RTO.
2. A fresh encrypted backup/snapshot with recorded timestamp and retention.
3. Restore of that recovery point into a new isolated branch/database.
4. Schema, constraints, row counts and business invariants, including Commerce orders/payments/inventory and Privacy Governance consent/revocation/deletion, reconciled against authoritative external events.
5. Measured restore and rollback RTO/RPO with zero unexplained reconciliation gaps.
6. Named incident commander, operators and independent approver.
7. Private central metrics/logs/traces for every service, dashboard and alert routing, with a real notification acknowledged by the named on-call owner.
8. Exercised provider outage, timeout/dependency failure, incident containment and traffic rollback, with immutable image digests and exact candidate/rollback SHAs.

## Smallest owner action required

Confirm a staging-only backup policy for this Neon project: snapshot frequency, retention period, and explicit acceptance of any usage/storage within the existing free-plan limits. Also nominate the database/reliability owner and independent approver, and provide approved RPO/RTO targets. No production resources or paid upgrades are requested.

## Evidence boundary

Provider reads: project metadata, branch inventory, snapshot inventory, default-branch schedule and read-only branch description. The historical drill document is `docs/release/evidence/2026-11-26-neon-snapshot-restore-drill.md`.

No backup/restore operation, deployment, traffic switch, application E2E, alert delivery, payment reconciliation, or production operation was executed. REL-10 remains BLOCKED; this note does not change any of the 23 gate statuses.


## 2026-12-06 scheduled deletion-reconciliation execution

A fresh scheduled GitHub Actions run on exact current main SHA `39cf322024b649ee370eadf064a5e6270a018332` failed before invoking the appearance service:

- Workflow: `.github/workflows/appearance-deletion-reconciliation.yml`
- Run: [47589384744](https://github.com/cirvannaco-png/Cirvanna-demo/actions/runs/47589384744)
- Job: `reconcile`, failed at step `Check deployment credentials`.
- Step `Process queued appearance deletions` was skipped.
- The workflow requires repository Actions secrets `APPEARANCE_SERVICE_URL` and `APPEARANCE_SERVICE_TOKEN`.
- No deletion request was sent. This is a fail-closed operational stop, not proof that queued deletions are empty or processed.

This is direct evidence that scheduled privacy-deletion reconciliation is not operationally active on current mainline. It affects REL-09 and REL-10 procedures and should be included in REL-23 private telemetry/alerting.

**Smallest owner action:** configure the two named repository Actions secrets with the approved staging appearance-service HTTPS endpoint and scoped service token. Do not place secret values in issues, PR comments, logs or evidence files. Then manually dispatch the workflow and verify authenticated successful processing plus independently reconciled queue state. A green credential preflight alone is not deletion proof.

No secret values were accessed or printed. No workflow, provider, database or production setting was changed.


## 2026-12-06 evening live Neon provider recheck (read-only)

**Observed:** 2026-12-06 19:37 Africa/Nairobi.  
**Project:** `cirvanna-catalog-staging` / `twilight-leaf-50209271`.  
**Region / engine:** AWS `eu-central-1`, PostgreSQL 17.  
**Plan:** `free_v3`; branch logical-size limit 1 GiB; PITR history retention 21,600 seconds (6 hours).

Live read-only Neon API results:

- Project state: active; default compute is 0.25 CU min/max with immediate scale-to-zero.
- Project settings report `block_public_connections=false`; allowed-IP list is empty. No change was made. This remains an infrastructure/security review item before accepting any deployed service connection.
- Branch inventory: exactly two branches. Default `main` (`br-empty-unit-bhpa7igy`) is `ready`, unprotected. Historical `cirvanna-staging-restore-drill-2026-11-26` (`br-damp-firefly-bhc4lboy`) is `ready`, restored from `snap-lingering-hat-bhgnln33`.
- Snapshot inventory: **0 snapshots**.
- Automatic snapshot schedule on the default branch: **empty**.
- Project settings updated at `2026-12-05T16:59:45Z`; no settings were changed in this recheck.

The recheck confirms the previous recovery blocker remains. The historical restored branch is not a fresh recovery point. Six-hour PITR history is not equivalent to a retained scheduled backup plus a tested isolated restore, and it does not satisfy the gate's measured recovery evidence.

## Current REL-10 decision and smallest owner action

REL-10 remains **BLOCKED**. No snapshot was created, no schedule was configured, no branch restored, no database row read or changed, no compute provisioned and no paid resource used.

Before any provider mutation, the owner must confirm:
1. A staging-only snapshot frequency and retention policy that fits the existing free-plan limits (or explicitly approve a different plan; no upgrade is assumed).
2. Named database/reliability operator and independent approver.
3. Approved RPO and RTO targets.

After that decision, the authorized operator can configure the approved staging schedule, create a fresh recovery point, restore into a new isolated branch, and reconcile schema plus Commerce/Privacy Governance invariants. Record measured restore duration and data-loss window. Do not finalize or replace the default branch as part of this drill.

This recheck is provider-state evidence only; it is not a backup/restore exercise, an operational pass, or a release-gate promotion.
