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

PR [#390](https://github.com/cirvannaco-png/Cirvanna-demo/pull/390), exact head `4cf80943f733ce9288a764e1c2520acc18e6f448), adds a regression proving that a wrong bearer token and an undersized configured secret are rejected before the request body is read. At observation, worker-security and privacy-governance checks passed; the container image build was still in progress (2/3 checks complete).

This is code/CI evidence only. No GPU worker was deployed, no provider credentials were configured, and no Try-On inference or image-quality acceptance was executed. PR #390 remains dependent on parent visual PR #365 and has no independent review.

## External deployment boundary

The latest read-only Render inspection records only one Cirvanna service: the free Catalog staging service, deployed from an older integration branch, with auto-deploy disabled. No Identity Learning, Twin Registry or Marketplace BFF Auth service connection was verified. No approved production infrastructure, GPU worker, production deployment or paid resource was provisioned.

No Stripe transaction, Shopify mutation, production database mutation, provider deletion, or live inference was performed in this run.

## Required operator actions

1. An independent reviewer must review PR #389 before any staging credential procedure is executed.
2. An authorized staging database operator must run the reviewed PR #389 procedure against the verified Cirvanna staging project using the approved secret manager, then verify each service LOGIN and negative cross-schema access before binding each credential only to its matching service.
3. The repository administrator must configure `APPEARANCE_SERVICE_URL` and `APPEARANCE_SERVICE_TOKEN` as protected repository secrets pointing to the approved, deployed Appearance provider; rerun the scheduled reconciliation and independently verify deletion propagation.

Until these actions and their provider-backed evidence exist, REL-03 and REL-09 remain blocked. This document records blockers; it does not close either gate.
