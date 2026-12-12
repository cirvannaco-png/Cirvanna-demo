# REL-14 continuation — exact-head CI and staging privilege verification

**Observed:** 2026-12-11 (UTC, GitHub/Supabase provider timestamps)
**Gate owner:** Evening Click It / Look It deletion and derivative-protection workstream
**Gate:** REL-14 — remains IN_PROGRESS
**Main:** `e15ad0717b1ac6635f0e249753f4025f9d0142f0`
**PR:** [#459](https://github.com/cirvannaco-png/Cirvanna-demo/pull/459)
**Branch:** `fix/rel14-supabase-rls-readiness-current-main-2026-12-09`
**Exact observed PR head before this evidence-only commit:** `80a04981d49644083bbccdf58ea66fbabeec1fa1`
**Comparison:** 35 commits ahead / 0 behind main.

## Exact-head CI

All six required PR check runs completed successfully on `80a04981d49644083bbccdf58ea66fbabeec1fa1`:

- Asset Service: [run 48833341591](https://github.com/cirvannaco-png/Cirvanna-demo/actions/runs/48833341591)
- Privacy Governance: [run 48833341620](https://github.com/cirvannaco-png/Cirvanna-demo/actions/runs/48833341620)
- Appearance: [run 48833341631](https://github.com/cirvannaco-png/Cirvanna-demo/actions/runs/48833341631)
- Architecture: [run 48833341593](https://github.com/cirvannaco-png/Cirvanna-demo/actions/runs/48833341593)
- Container image matrix: [run 48833341621](https://github.com/cirvannaco-png/Cirvanna-demo/actions/runs/48833341621)
- Virtual Try-On: [run 48833341591](https://github.com/cirvannaco-png/Cirvanna-demo/actions/runs/48833341591)

These are hosted GitHub Actions results. No local execution is claimed. The new evidence-only commit must itself receive exact-head checks.

## Read-only Supabase staging verification

Connected project: `cirvanna-staging`, project ref `opmfudcofezmatqqsfho`, region `eu-central-1`, status `ACTIVE_HEALTHY`.

Read-only SQL and Supabase metadata confirmed:

- `public.asset_objects` has RLS enabled and zero rows.
- The applied asset migrations are `asset_objects_base`, `asset_lifecycle_provenance`, `asset_purge_completion`, and `asset_objects_rls`.
- No policy exists on `public.asset_objects`.
- `anon` and `authenticated` have no table grants.
- The broad Supabase `service_role` still has SELECT, INSERT, UPDATE, DELETE, REFERENCES, TRIGGER and TRUNCATE grants and has `BYPASSRLS=true`.
- The dedicated `asset_service_service` role does not yet exist.
- Supabase security advisor reports one informational `rls_enabled_no_policy` finding for `public.asset_objects`.
- No Edge Functions are deployed.

The absence of a client-facing RLS policy currently denies ordinary client-role access, but the broad `service_role` privilege path remains. This is not acceptable as the final least-privilege runtime design. The provider state does not yet include the dedicated service role or a staging LOGIN principal.

No staging DDL, data, bucket, object, credential, secret, or service was changed or created. No deployment or paid provisioning occurred.

## Cross-schedule dependency — PR #463 / REL-17

PR [#463](https://github.com/cirvannaco-png/Cirvanna-demo/pull/463) owns the dedicated runtime role work. It adds `0004_runtime_role_grants.sql`, revokes direct grants from `service_role`, creates a NOLOGIN/NOBYPASSRLS group role, and adds PostgreSQL privilege assertions. It overlaps the Asset Service CI workflow and API test file with this PR; do not edit those shared files concurrently.

The REL-17 migration must be reconciled with the staging migration history and deployment identity before use. Its NOLOGIN/NOINHERIT group role also requires an explicit, reviewed runtime role-membership/SET ROLE strategy for the future LOGIN principal; that wiring is not evidenced by the current PR description or staging state. Do not create the LOGIN principal or apply the migration until the required independent security approval is recorded.

## Review and release boundary

GitHub currently returns zero submitted reviews and zero inline review threads for PR #459. User-reported external review is not substituted for a formal independent review tied to the current exact head.

Main remains unprotected (branch protection disabled). No merge or protection bypass was performed.

No real Asset Service deployment, S3 upload/read/delete transaction, cross-user provider denial test, CDN/cache/replica/backup purge proof, or independent privacy/security assessment is available. Click It remains disabled; Look It remains separate.

**Gate result:** REL-14 remains IN_PROGRESS. Accepted gate movement: 0/23. CI success is necessary but does not satisfy provider-backed deletion and independent review acceptance.
