# Supabase staging read-only verification — 2026-12-04 evening

**Observed:** 2026-12-04 20:19 Africa/Nairobi  
**Project:** `cirvanna-staging` (`opmfudcofezmatqqsfho`)  
**Region:** `eu-central-1` (Frankfurt)  
**Status:** `ACTIVE_HEALTHY`  
**Database:** PostgreSQL 17.12  
**Classification:** live provider read-only verification; no staging mutation; no release-gate promotion

## Provider and migration state

The connected Supabase project inventory and project detail both identify the expected Cirvanna staging project as ACTIVE_HEALTHY in Frankfurt. The migration inventory returned **23 applied migrations**, with latest version `20261125170001` (`bff_0001_auth_private_sessions`).

## Runtime role state

A read-only `pg_roles` query found the six expected app/service group roles:

- `identity_learning_app` and `identity_learning_service`
- `twin_registry_app` and `twin_registry_service`
- `twin_registry_app` and `twin_registry_service`
- `cirvanna_bff_auth_app` and `cirvanna_bff_auth`

All six are NOLOGIN, non-superuser, non-createdb, non-createrole, non-replication and non-BYPASSRLS roles. The app-to-service memberships have `admin_option=false`, `inherit_option=true`, and `set_option=true`.

The three dedicated Cirvanna LOGIN principals are still absent: **0/3 present**. The `postgres` role is LOGIN and BYPASSRLS; the catalog shows it as a member of the three service groups with `admin_option=true`, `inherit_option=false`, and `set_option=false`. Application services must not use `postgres`, `service_role`, or the NOLOGIN groups as their runtime credentials.

## Private-schema RLS state

- Private tables checked: **16**
- RLS enabled: **16/16**
- FORCE RLS: **0**
- Policies in the three private schemas: **16**

The absence of FORCE RLS is not accepted as proof that owner connections are safe. Runtime services still require dedicated non-owner, non-BYPASSRLS LOGIN principals and verified positive/negative service-isolation probes.

## Supabase advisor observations

The project issue scan returned 30 informational unused-index findings. No indexes were dropped or changed; unused-index advisories are not sufficient workload evidence for destructive tuning.

## Mutation and acceptance boundary

All provider checks in this run were read-only: project inventory/detail, migration inventory, advisor scan, and SELECT queries against PostgreSQL catalogs. No DDL, DML, role creation, password generation, credential rotation, secret binding, migration application, service connection, paid provisioning or deployment occurred.

This evidence supports the staging database and security review only. It does **not** pass REL-03 or REL-09. Both remain blocked until the exact-head provisioning change receives independent security approval, an authorized operator executes the guarded procedure through the approved secret manager, all three dedicated LOGINs pass positive and negative access probes, deployed services use those credentials, and restore evidence is verified.

The fixed release denominator remains **23 gates; 0 passed / 23 blocked**.
