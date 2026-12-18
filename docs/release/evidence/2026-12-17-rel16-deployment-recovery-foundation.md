# 2026-12-17 REL-16 implementation promotion — deployment and recovery foundation

Observation baseline: `main` at `e15ad0717b1ac6635f0e249753f4025f9d0142f0`.

This supports promotion from `blocked` to `in_progress` only. It is not canonical deployment acceptance, a production release, or a successful rollback/DR exercise.

## Repository implementation evidence

- `infrastructure/deployment/canonical-stack.json` defines the 21-service canonical graph and 10 logical PostgreSQL stores.
- All 21 services declare containerization. The VTON model worker is the one service whose build context is not yet marked CI-verified.
- The canonical inventory deliberately sets all `production_enabled=false`, `deployment.production_platform=null`, `production_environment_id=null`, `production_release_commit=null`, and `operationally_complete=false`.
- Architecture tests enforce dependency integrity, sole public ingress, build-context existence and fail-closed production readiness. PR [#477](https://github.com/cirvannaco-png/Cirvanna-demo/pull/477) ran Architecture validation successfully on head `3349b430befaba3b4eba4e85047a5c5cceb1bd3c` (run `50046678705`), including canonical deployment inventory validation and rollback evidence structure validation.
- PR [#468](https://github.com/cirvannaco-png/Cirvanna-demo/pull/468) has successful exact-head REL-10 recovery-drill, Architecture and Supabase LOGIN provisioning contract workflows (run IDs `49979357118`, `49979357133`, `49979357140`). These are code/contract tests, not a provider-backed recovery exercise.

## Live deployment observation

Read-only Render inspection of the Cirvanna workspace found one Cirvanna service: `cirvanna-catalog-staging-bpqz`, Frankfurt, Free plan, branch `main`, auto-deploy disabled. Its latest live deploy is commit `3d6ed4d129bc8108f28a9ee6e14ea5be11156370`, not current main. Its network allowlist is `0.0.0.0/0`. No other Cirvanna services were present in that workspace. No changes were made.

Read-only Supabase inspection found the Frankfurt staging project healthy with 27 migrations applied, but no dedicated LOGIN role for the service group roles; the application runtime connections remain unverified. The private storage bucket is configured non-public and `storage.objects` has RLS enabled with no direct client policies, which is fail-closed but does not prove deployed Asset Service access or deletion.

## Remaining REL-16 acceptance blockers

- Approved canonical deployment platform and environment for the complete service graph.
- Service-specific secrets and non-owner runtime LOGIN principals; deployed private service connections.
- Provisioned managed data stores, exact migration parity, encrypted backups and isolated application restore.
- Immutable image digests for every service, including verified VTON worker build context.
- Private centralized telemetry, tested alerts and named on-call ownership.
- Actual staging dependency-failure and rollback exercises, schema compatibility, event reconciliation, measured RPO/RTO, and independent approval.

## Safety boundary

No paid provisioning, production deployment, production database mutation, secret change, service configuration change, live payment, or destructive provider operation was performed. The only Render/Supabase actions were read-only inspection.
