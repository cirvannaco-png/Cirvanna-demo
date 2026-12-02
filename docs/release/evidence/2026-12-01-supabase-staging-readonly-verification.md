# Supabase staging read-only verification — 2026-12-01

**Classification:** partial provider-backed engineering evidence; not production certification.  
**Source:** connected Supabase project inspection and read-only PostgreSQL catalog queries.  
**No DDL, DML, role creation, credential change, migration application or deployment was performed.**

## Project and migration state

- Project: `cirvanna-staging` (`opmfudcofezmatqqsfho`)
- Region: `eu-central-1` (Frankfurt)
- Status: `ACTIVE_HEALTHY`
- PostgreSQL: 17.12
- Applied Supabase migration history: 23; latest `20261125170001` (`bff_0001_auth_private_sessions`)
- Main at `c3f52450306dbd77c5cbdba6687a3a65bbef8f4e` contains the matching service migration chain: 17 Identity Learning + 5 Twin Registry + 1 Marketplace BFF = 23.

This confirms a real, healthy managed staging database and that the expected private-schema migration history has been applied. It does not prove that any application service is connected to it.

## Private-schema RLS and grants

Read-only catalog inspection found:

| Schema | Tables | RLS enabled | FORCE RLS | Policies |
|---|---:|---:|---:|---:|
| `auth_private` | 2 | 2 | 0 | 2 |
| `identity_private` | 12 | 12 | 0 | 12 |
| `twin_private` | 2 | 2 | 0 | 2 |
| **Total** | **16** | **16** | **0** | **16** |

The migrations revoke private-schema usage from `PUBLIC`, `anon` and `authenticated`. The connected catalog audit confirmed the service-specific policies and schema grants. All 16 private tables are owned by `postgres`.

The custom service group roles have `BYPASSRLS=false`; the `postgres` owner has `BYPASSRLS=true`. FORCE ROW LEVEL SECURITY is not enabled on these tables. The runtime must therefore never connect as the project owner or a broad bypass role.

## Runtime identity blocker

The required group roles exist, but they are non-login roles:

- `identity_learning_service` — NOLOGIN; the app group role `identity_learning_app` is a member.
- `twin_registry_service` — NOLOGIN; `twin_registry_app` is a member.
- `cirvanna_bff_auth` — NOLOGIN; `cirvanna_bff_auth_app` is a member.

None of those Cirvanna app/group roles can log in. The only login roles returned by the catalog audit were Supabase/platform roles (`authenticator`, `pgbouncer`, `postgres` and platform administrators); `authenticator` is not a member of the Cirvanna service groups. The `postgres` role is a member of the groups but bypasses RLS and owns the tables, so it is not an acceptable application runtime identity.

Repository configuration requires dedicated least-privilege LOGIN users for:

- `IDENTITY_DATABASE_URL` — member of `identity_learning_service`
- `TWIN_REGISTRY_DATABASE_URL` — member of `twin_registry_service`
- `AUTH_SESSION_DATABASE_URL` — member of `cirvanna_bff_auth`

Those LOGIN users and connection secrets are not provisioned. No deployed Identity Learning, Twin Registry or BFF Auth service connection was verified. The inspected Render workspace currently has only the Catalog staging service.

**Smallest required operational action:** have the staging database owner provision one dedicated, non-owner, non-BYPASSRLS LOGIN principal per service, grant membership only in its corresponding NOLOGIN group, and deliver each connection URL through the approved secret manager to the matching deployed service. Do not use `postgres` or `service_role`; do not place passwords in Git or chat. Then run connection/readiness and negative cross-schema access tests from the actual service containers.

## Security advisor and remaining verification

- Security advisor: 0 critical, 0 warning, 30 informational findings (unused-index advisories). Do not drop indexes without workload evidence.
- No backup/restore drill was run against this Supabase project.
- No application-level service connection, consent lifecycle, age-evidence, Twin ownership, BFF session, deletion or cross-service negative-access test was run against this provider.
- No production database, paid resource, external provider state or live payment was changed.

## Acceptance disposition

The managed-PostgreSQL acceptance gate remains **BLOCKED**. The active staging project and applied migration/RLS evidence are useful prerequisites, but the missing service LOGINs, real service connections and restore/failure evidence prevent acceptance. No release-gate denominator or threshold was changed.


## 2026-12-02 read-only refresh

**Observed:** during the 2026-12-02 morning execution block (Africa/Nairobi; exact minute not recorded).  
**Canonical main at refresh:** `8bf550e4fbd9730cb54b654cb782e337800da3b5`.

The connected provider was queried again directly; no credentials were requested or exposed.

- Project remains `ACTIVE_HEALTHY` in `eu-central-1` (Frankfurt), PostgreSQL 17.12.
- The provider reports 23 applied migrations, latest `20261125170001` (`bff_0001_auth_private_sessions`).
- The private schemas still contain 16 tables: `auth_private` 2, `identity_private` 12, `twin_private` 2. A fresh catalog query reports RLS enabled on 16/16, 16 policies, FORCE RLS on 0/16, and all 16 tables owned by `postgres`.
- All six reviewed application/service group roles exist with `NOLOGIN`, `INHERIT`, and no superuser, create-database, create-role, replication or BYPASSRLS privilege.
- The only app-to-service memberships are `identity_learning_app → identity_learning_service`, `twin_registry_app → twin_registry_service`, and `cirvanna_bff_auth_app → cirvanna_bff_auth`. Each has `ADMIN FALSE`, `INHERIT TRUE`, `SET TRUE`; the service groups have no parent-role memberships. The `postgres` owner is separately recorded as an administrative member with `INHERIT FALSE` and `SET FALSE` on those groups.
- None of `cirvanna_identity_learning_login`, `cirvanna_twin_registry_login`, or `cirvanna_bff_auth_login` exists. No service LOGIN or deployed application connection was created or verified.
- Supabase security, performance and health checks completed. The returned findings were 30 informational unused-index notices; no warning/critical finding appeared in the returned result.

### Reproducible read-only probes

Migration history:
```sql
SELECT version, name
FROM supabase_migrations.schema_migrations
ORDER BY version;
```

Private-schema RLS, FORCE RLS, policy and ownership counts:
```sql
SELECT n.nspname AS schema,
 (SELECT count(*) FROM pg_class c WHERE c.relnamespace=n.oid AND c.relkind='r') AS tables,
 (SELECT count(*) FROM pg_class c WHERE c.relnamespace=n.oid AND c.relkind='r' AND c.relrowsecurity) AS rls_enabled,
 (SELECT count(*) FROM pg_class c WHERE c.relnamespace=n.oid AND c.relkind='r' AND c.relforcerowsecurity) AS force_rls,
 (SELECT count(*) FROM pg_policies p WHERE p.schemaname=n.nspname) AS policies,
 (SELECT count(*) FROM pg_class c WHERE c.relnamespace=n.oid AND c.relkind='r'
   AND c.relowner=(SELECT oid FROM pg_roles WHERE rolname='postgres')) AS postgres_owned
FROM pg_namespace n
WHERE n.nspname IN ('auth_private','identity_private','twin_private')
ORDER BY n.nspname;
```

Role attributes and membership options were inspected through read-only joins over `pg_roles` and `pg_auth_members`; the observed results are summarized above. No password, connection URI, token, or secret value is included in this evidence.

### Updated acceptance disposition

The managed-database gate remains **BLOCKED**. The database and migration/RLS prerequisites are provider-verified, but three dedicated LOGIN principals, service-specific secret-manager bindings, real service connections, positive/negative per-service access probes, and a restore drill remain outstanding. The next safe operation is the separately authorized operator runbook in this PR; this refresh did not execute it.
