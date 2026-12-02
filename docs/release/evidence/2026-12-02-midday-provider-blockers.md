# Midday provider and release blockers — 2026-12-02

**Observed:** 2026-12-02 13:10 Africa/Nairobi (10:10 UTC)  
**Canonical main:** `8bf550e4fbd9730cb54b654cb782e337800da3b5`  
**Classification:** blocker and CI evidence only; not production acceptance.

## Current repository and release state

- GitHub pagination returned 379 unique branches and 354 pull requests: 4 open, 223 merged, 127 closed-unmerged.
- The branch register records 113 pending branch dispositions; 17 pending branch commit sets are SHA-enumerated and 96 still require commit-set enumeration. This run resolved nine additional branch dispositions with 26 exact unique commit SHAs. No branch was deleted or force-pushed.
- The fixed release denominator remains 23: **0 passed / 23 blocked**. No gate status or acceptance criterion changed.

## Managed Supabase staging

The latest read-only provider inspection records the Cirvanna staging project as ACTIVE_HEALTHY in Frankfurt (eu-central-1), PostgreSQL 17.12, with 23 applied migrations. The three private schemas contain 16 tables; RLS is enabled on 16/16, there are 16 policies, FORCE RLS is enabled on 0/16, and the tables are owned by `postgres`.

No dedicated LOGIN principals exist for Identity Learning, Twin Registry or BFF Auth. The application/service groups remain NOLOGIN. No service-specific application connection, credential binding, backup restore drill or negative cross-service access test has been verified.

PR [#389](https://github.com/cirvannaco-png/Cirvanna-demo/pull/389), head `699de0608d711523f676d4f2f1cdfe372c928bcd`, adds an operator-run SQL procedure with all-role preflight, atomic role creation, interactive `psql \\password` prompts, explicit least-privilege membership and PostgreSQL 17 contract tests. Exact-head hosted CI passed 3/3 (Architecture, Privacy Governance, PostgreSQL role-provisioning contracts). The PR was moved to ready for independent review.

**No staging SQL was executed.** No role was created, password generated, credential rotated, secret bound, migration applied, or database row changed. The operator procedure remains unexecuted.

## Appearance deletion reconciliation

Main workflow [run 46776869330](https://github.com/cirvannaco-png/Cirvanna-demo/actions/runs/46776869330), job 143104532881, failed before provider processing because the repository secrets `APPEARANCE_SERVICE_URL` and `APPEARANCE_SERVICE_TOKEN` are absent. The job log shows the explicit preflight error and exit before the provider request. The workflow remains fail-closed; no check was skipped and no privacy safeguard was weakened.

This is a provider-configuration blocker, not a code-test regression. Deletion propagation through the real Appearance provider, asset store, derivatives, replicas, caches and CDN remains unverified.

## CVI upload authentication hardening

PR [#390](https://github.com/cirvannaco-png/Cirvanna-demo/pull/390), exact head `4cf80943f733ce9288a764e1c2520acc18e6f448`, adds a regression proving that a wrong bearer token and an undersized configured secret are rejected before the request body is read. At observation, worker-security and privacy-governance checks passed; the container image build was still in progress (2/3 checks complete).

This is code/CI evidence only. No GPU worker was deployed, no provider credentials were configured, and no Try-On inference or image-quality acceptance was executed. PR #390 remains dependent on parent visual PR #365 and has no independent review.

## External deployment boundary

The latest read-only Render inspection records only one Cirvanna service: the free Catalog staging service, deployed from an older integration branch, with auto-deploy disabled. No Identity Learning, Twin Registry or Marketplace BFF Auth service connection was verified. No approved production infrastructure, GPU worker, production deployment or paid resource was provisioned.

No Stripe transaction, Shopify mutation, production database mutation, provider deletion, or live inference was performed in this run.

## Required operator actions

1. An independent reviewer must review PR #389 before any staging credential procedure is executed.
2. An authorized staging database operator must run the reviewed PR #389 procedure against the verified Cirvanna staging project using the approved secret manager, then verify each service LOGIN and negative cross-schema access before binding each credential only to its matching service.
3. The repository administrator must configure `APPEARANCE_SERVICE_URL` and `APPEARANCE_SERVICE_TOKEN` as protected repository secrets pointing to the approved, deployed Appearance provider; rerun the scheduled reconciliation and independently verify deletion propagation.

Until these actions and their provider-backed evidence exist, REL-03 and REL-09 remain blocked. This document records blockers; it does not close either gate.

 
## Evening execution refresh — 2026-12-02

**Observed:** 2026-12-02 19:50 Africa/Nairobi (16:50 UTC).  
**Canonical main:** `8bf550e4fbd9730cb54b654cb782e337800da3b5`.  
**Classification:** live read-only provider evidence and exact-head CI; not production acceptance.

### Repository and PR reconciliation

- Complete GitHub pagination returned 379 branches and 354 pull requests (4 open, 223 merged, 127 closed-unmerged); all 379 branch names match the register.
- Corrected three stale branch-head entries: main `8bf550e4fbd9730cb54b654cb782e337800da3b5`, PR #388 pre-update head `335f935d3ff17c2daee31a503a7a54616a85c7ec`, and `audit/acceptance-ledger-23gate-2026-12-01-evening` head `1217625f6d872b3f385a4f69bccba37ef4801523`.
- The acceptance-ledger source branch has four unique commits vs main: `dea0c712b77481b179317599223f24de801da552`, `6dd941d6d69bc8bfd9d325f72ac1ffe4afa4d9fc`, `a9580802c8bfa2fd72547ba65367ce6cc6e3ef33`, and `1217625f6d872b3f385a4f69bccba37ef4801523`. The two post-close commits contain older 376-branch/350-PR audit snapshots, superseded by PR #388's newer 379/354 inventory. A content comparison confirms all 23 release-gate IDs, required flags and acceptance criteria are unchanged; only current evidence references were added to REL-03 and REL-09. The source branch is preserved.
- PR #365 head `8da3b177f8f1a7515ef10722d5b8327c28669466`: 85 ahead/0 behind, 136 paths, 24/24 GitHub Actions workflows successful; still draft, no independent approval.
- PR #388 pre-update head `335f935d3ff17c2daee31a503a7a54616a85c7ec`: 23 ahead/0 behind, 3 documentation paths, Architecture validation 1/1 successful. This evening's register/ledger/evidence updates trigger fresh exact-head CI.
- PR #389 head `699de0608d711523f676d4f2f1cdfe372c928bcd`: 13 ahead/0 behind, 4 paths, exact-head CI 3/3 successful; ready for independent review, operator SQL unexecuted.
- PR #390 head `4cf80943f733ce9288a764e1c2520acc18e6f448`: 5 child commits / 2 paths, 90 ahead/0 behind main through parent #365, exact-head CI 3/3 successful. It remains dependent on #365 and has no independent review.
- No independent APPROVED review exists on any of the four open PRs.

### Live Supabase staging recheck (read-only)

- Project `cirvanna-staging` is ACTIVE_HEALTHY in Frankfurt (`eu-central-1`), PostgreSQL 17.12, 23 applied migrations, latest `20261125170001`.
- All six app/service group roles are safe NOLOGIN roles; dedicated runtime LOGIN count remains **0**.
- Private schemas: 16/16 tables have RLS, 16 policies, FORCE RLS 0/16. The tables remain postgres-owned; do not use the owner or a broad BYPASSRLS role for application runtime.
- Supabase security/performance/health checks completed; 30 informational unused-index notices, zero warning/critical findings in the returned result.
- No DDL/DML, role creation, password generation, secret binding, migration or data-row access occurred. No deployed Identity Learning, Twin Registry or BFF Auth connection was verified.

### Live Render staging recheck (read-only)

- The Cirvanna workspace has one Cirvanna service: free Catalog staging in Frankfurt, deployed from `integration/private-identity-age-evidence-2026-11-25` at `955c7d563144af2c40783992ae55d32221cc0606`, 82 commits behind main.
- Auto-deploy is off; network allowlist is `0.0.0.0/0`. The 24-hour query returned no datapoints for request count, p95 latency, CPU, memory or instance count.
- No current-main staging deployment, Identity/Twin/BFF Auth service, GPU worker, or real Try-On inference is verified.

### Acceptance and release boundary

The fixed denominator remains **23: 0 passed / 23 blocked**. No gate moved and no percentage gain is claimed. Click It remains disabled; Look It remains separate. No Stripe transaction, Shopify mutation, production DB mutation, paid provisioning, production deployment or GPU inference occurred. The existing Appearance deletion workflow remains fail-closed until protected `APPEARANCE_SERVICE_URL` and `APPEARANCE_SERVICE_TOKEN` secrets are configured by the authorized repository operator.

### Smallest required actions

1. Independent reviewers must review #365/#390 and #389; #390 must be reviewed with its parent candidate.
2. An authorized staging operator must execute the reviewed #389 procedure using the approved secret manager, verify each service LOGIN and negative cross-schema access, then bind credentials only to the matching services.
3. The repository administrator must configure the approved Appearance provider URL/token as protected secrets, then rerun and independently verify source/derivative/replica/cache/CDN deletion.
