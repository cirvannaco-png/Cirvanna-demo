# REL-03 / deletion-processing execution follow-up — 2026-12-06

## Scope and decision

This session continued the existing REL-03 managed-database migration and recovery gate. The fixed release denominator remains 23. REL-03 remains **BLOCKED**; this note does not promote a gate or certify production readiness.

## Live Neon recovery evidence

Project: `cirvanna-catalog-staging` (`twilight-leaf-50209271`), Frankfurt (`aws-eu-central-1`), PostgreSQL 17.

- Default/source branch: `br-empty-unit-bhpa7igy` (`main`), observed `ready`.
- Existing fresh manual snapshot: `snap-sweet-silence-bhx5udex`, created `2026-12-06T19:04:28Z`, expires `2026-12-13T19:00:00Z`.
- Isolated restore branch: `br-late-sun-bhwzoy9y`, observed `ready`, `restore_status=restored`, restored from the snapshot above, and `default=false`.
- The source/default branch was not replaced or mutated by the restore.
- Source and restore both expose the same 11 application databases. In `cirvanna_appearance`, source and restore both expose the same four tables: `appearance_look_consent_events`, `appearance_look_deletions`, `appearance_look_sessions`, and `appearance_look_versions`.
- On the isolated restore, a read-only probe authenticated as `cirvanna_appearance_runtime` confirmed access to the look and deletion tables; the deletion table currently contains zero jobs.
- A second snapshot request in this session was rejected by the provider with `snapshots limit exceeded`; no additional snapshot or restore branch was created. The existing 6 December recovery point remains available until its recorded expiry.

The broader 11-database row-count, schema-revision, constraint, index and trigger drill is recorded in [the live Neon restore verification](2026-12-06-rel03-live-neon-restore-verification.md). Its recorded acceptance boundary still applies: schema-level evidence is not a deployed service/API checkout or production restore certification.

## Authenticated appearance-deletion processing

- Main is `39cf322024b649ee370eadf064a5e6270a018332`.
- Scheduled GitHub Actions run `47589384744` for `.github/workflows/appearance-deletion-reconciliation.yml` completed with failure at **Check deployment credentials**. **Process queued appearance deletions** was skipped; no deletion request was sent.
- The workflow requires repository secrets `APPEARANCE_SERVICE_URL` and `APPEARANCE_SERVICE_TOKEN`. The workflow's preflight is fail-closed; do not bypass it or put tokens in Git, logs, or chat.
- The connected Render workspace contains the catalog staging service but no deployed Appearance Intelligence service. The Supabase staging project is `ACTIVE_HEALTHY`, has 23 migrations, and currently exposes no Edge Functions.
- A staging Appearance service deployment attempt with database and bearer credentials was blocked by platform security checks. No service was created, no secret was exposed, and no deployment was reported as successful.
- The restored appearance database's runtime-role probe found zero queued deletion jobs. This proves database reachability and role access only; it does not prove a deletion job can revoke consent at Identity Learning, delete Asset Service objects, retry failures, or clear downstream replicas/caches.

## PR and review status

- PR #389 head: `b2d55053a5339e9f22dc58bafb0c08517990ca32`; exact-head checks: Architecture, PostgreSQL role provisioning contracts, Privacy Governance and image builds all succeeded (4/4). Compare to current main: 34 commits ahead, 0 behind.
- PR #389 has a technical COMMENTED review by the repository owner, explicitly not an independent security approval. No independent APPROVED review is recorded.
- PR #388 head: `85fbbcbf1a5a7820a847a2771bb0427191048183`; compare to current main: 111 commits ahead, 0 behind. No PR review is recorded.
- No qualifying PR was merged. Main remains unchanged.

## Remaining REL-03 blockers

1. Independent security/database review of the exact PR #389 head.
2. Authorized execution of the guarded Supabase staging LOGIN provisioning flow, followed by per-service positive and negative database authorization probes and protected secret-manager binding.
3. Deployed, authenticated Identity Learning, Twin Registry where required, and Asset Service connections; the appearance deletion worker cannot complete real jobs without its consent and asset providers.
4. Real service/API recovery and deletion transactions, with provider-backed idempotency, retry, owner isolation, and deletion propagation evidence.
5. Independent verification of the recovery evidence and the exact candidate commit.

No production database, production deployment, live payment, destructive branch operation, or safety-control change was performed.
