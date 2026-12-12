# Supabase staging: provision dedicated service LOGIN roles

**Scope:** operator runbook for the existing Cirvanna staging project only. This does not apply migrations, change table data, deploy services, or provision production credentials.

## Why this exists

The staging audit found that the existing Identity Learning, Twin Registry, and BFF Auth privilege groups are NOLOGIN roles and that no dedicated Cirvanna LOGIN principals or deployed service connections were present. The Asset Service groups are introduced by migration `0005_runtime_role_grants.sql` and are not yet present in staging. The application must not connect as Supabase's `postgres` owner role or a broad service role.

The existing migration chains define these privilege groups:

| Service | LOGIN principal | Existing NOLOGIN application group | Service group |
|---|---|---|---|
| Identity Learning | `cirvanna_identity_learning_login` | `identity_learning_app` | `identity_learning_service` |
| Twin Registry | `cirvanna_twin_registry_login` | `twin_registry_app` | `twin_registry_service` |
| Marketplace BFF Auth | `cirvanna_bff_auth_login` | `cirvanna_bff_auth_app` | `cirvanna_bff_auth` |
| Private Asset Service | `cirvanna_asset_service_login` | `asset_service_app` | `asset_service_service` |

The intended membership chain is LOGIN → app group → service privilege group. The migration-created policies and grants remain the authority for table access.

## Preconditions — stop if any are false

1. Confirm the target is the Cirvanna staging project `cirvanna-staging` in Frankfurt (`eu-central-1`), not production or another project.
2. Confirm the service migrations are applied: Identity Learning `0010_runtime_role_grants.sql` and `0017_private_service_rls.sql`; Twin Registry `0004_runtime_role_grants.sql` and `0005_private_service_rls.sql`; Marketplace BFF `0001_auth_private_sessions.sql`; Asset Service `0004_asset_objects_rls.sql` and `0005_runtime_role_grants.sql`.
3. Confirm all eight expected app/service group roles exist and are NOLOGIN. Confirm none of the four LOGIN names already exists. The script intentionally aborts rather than silently reusing or rotating an existing principal.
4. Use an approved secret-manager or protected operator workstation. Do not paste the database URI or passwords into chat, Git, shell history, CI logs, or issue comments.

## Provision

From a trusted operator shell, retrieve the owner/admin connection URI from the approved secret manager into `STAGING_DATABASE_URL` without echoing it. Set the expected project ref explicitly, then invoke **only** the guarded wrapper:

```sh
export CIRVANNA_EXPECTED_SUPABASE_PROJECT_REF=opmfudcofezmatqqsfho
python3 scripts/ops/provision_supabase_staging_logins.py
```

Do not invoke the SQL file directly with `psql`: that bypasses the executable project-host and TLS guard. The wrapper validates the exact project ref, database hostname, database name, credentials, port and TLS mode before starting `psql`.

The SQL first verifies that all eight existing app/service group roles are present, inherited, non-login and non-privileged, and that each app group belongs only to its expected service group. It also rejects service groups that inherit any additional role, preventing hidden transitive privilege expansion. The LOGIN membership is granted with explicit non-admin, inherited, settable options. All checks complete before any principal is created. The four principals and memberships are created in one transaction with `NOLOGIN`; therefore, interruption during password entry cannot leave a passwordless network-login role. The `\\password` psql commands prompt interactively; use a unique randomly generated password for each role. Only after all four prompts complete does a separate transaction enable `LOGIN` on all four principals atomically. Do not provide passwords through `-v`, environment-expanded SQL, or command-line arguments.

If the script is interrupted after role creation or during password entry, all newly created principals remain `NOLOGIN`. Do not rerun it blindly: the preflight intentionally rejects pre-existing principal names. Inspect the four roles and memberships through the approved operator channel; then have the database owner either complete password setup and enable LOGIN under a reviewed recovery procedure, or remove the incomplete NOLOGIN principals. Never enable LOGIN before every password is set.

## Required verification before service configuration

- The final query must return exactly four rows, with `rolcanlogin=true`, all privilege-escalation flags false, `member_of_expected_group=true`, `direct_membership_count=1`, and `membership_options_safe=true`.
- Verify effective privileges while connected as each LOGIN principal: it must have exactly one direct membership (its matching app group), inherit that group without admin option, and access only its own private schema and required tables; it must not own tables, create schemas, create roles/databases, bypass RLS, or access another service's private schema.
- Run negative cross-service SELECT/INSERT/UPDATE/DELETE probes and confirm denial. Run positive service-specific read/write probes only against disposable sentinel rows and roll back.
- Confirm the application connection uses the dedicated LOGIN principal, TLS, a bounded pool, and a secret-manager-backed URL. Do not use `postgres`, `service_role`, or the NOLOGIN group as the application credential.
- Configure only the matching service secret: `IDENTITY_DATABASE_URL`, `TWIN_REGISTRY_DATABASE_URL`, or `AUTH_SESSION_DATABASE_URL`, or `ASSET_DATABASE_URL`. Never reuse one service's credential for another.
- Rotate/revoke credentials through the secret manager and database owner workflow; do not edit SQL or commit passwords.

## Security and acceptance boundary

This runbook is not evidence that provisioning has occurred. No credential is created by CI, and no provider mutation is performed by this change. The database gate remains blocked until an authorized operator executes the procedure, verifies positive and negative access as each principal, binds secrets to deployed services, and records exact deployment and restore evidence. RLS enabled on tables does not make an owner or BYPASSRLS connection safe; the runtime must use these dedicated non-owner, non-BYPASSRLS principals.

## Executable target identity guard

Before any database mutation, retrieve the connection URI from the approved secret manager into `STAGING_DATABASE_URL` without echoing it. Set `CIRVANNA_EXPECTED_SUPABASE_PROJECT_REF=opmfudcofezmatqqsfho` explicitly and run:

```sh
python3 scripts/ops/provision_supabase_staging_logins.py
```

The wrapper is hard-bound to the Cirvanna staging project. It rejects a missing or incorrect expected project ref, any host other than `db.opmfudcofezmatqqsfho.supabase.co`, a database other than `postgres`, missing credentials, nonstandard ports, malformed or extra connection parameters, and any TLS mode other than exactly `sslmode=verify-full`. It removes the URI variable and inherited libpq routing/TLS/session overrides before starting `psql`, explicitly disables GSS encryption so it cannot take precedence over hostname-verified TLS, supplies the pinned connection fields through the child environment, and never prints the URI or password. The SQL file must not be run directly because doing so bypasses this target guard. Do not reuse this wrapper for another environment. This executable check supplements, and does not replace, independent review and operator authorization.


## Asset Service addition — 2026-12-12

The Asset Service migration chain now creates two non-login roles: `asset_service_service` (the table-privilege/RLS policy role) and `asset_service_app` (the only approved application group). The app group has exactly one inherited, settable membership in the service group; the service group has no memberships of its own. The guarded provisioning script creates `cirvanna_asset_service_login` as a dedicated LOGIN principal with exactly one membership in `asset_service_app`, then enables LOGIN only after all four password prompts succeed. The Asset Service runtime secret is `ASSET_DATABASE_URL`. Do not provision this principal until the independent security approval and staging operator authorization are recorded.
