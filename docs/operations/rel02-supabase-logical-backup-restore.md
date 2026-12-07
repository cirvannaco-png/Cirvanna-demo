# REL-02 Supabase logical backup and isolated restore runbook

## Scope

The scheduled backup workflow creates an encrypted, off-site logical backup using the pinned Supabase CLI. It stores separate SQL units for:

- Custom database roles
- Application schema
- Application table data
- `supabase_migrations` schema and migration history

The Supabase CLI excludes provider-managed schemas such as `auth` and `storage`, and the database does not contain the bytes of objects stored through the Supabase Storage API. This artifact is therefore an application-database recovery input, **not a complete Supabase project backup**. Auth users/settings, Storage objects, Edge Functions, Realtime configuration, extensions, webhooks, project settings, and any Vault/pgsodium root-key handling require separate provider-specific recovery steps.

## Isolated restore procedure

Only restore into a newly created, isolated staging project with compatible PostgreSQL major version and required extensions enabled. Never use the source database URL as the restore target. Keep the source project active until recovery and any required encryption-root-key transfer are complete.

Required environment variables:

- `BACKUP_AGE_IDENTITY`: path to the offline age private identity file. Keep this file outside the repository and never print it.
- `BACKUP_OBJECT`: path to the downloaded encrypted `.tar.gz.age` object.
- `SUPABASE_RESTORE_DB_URL`: connection URI for the isolated restore target.

Run on a trusted operator workstation with `age`, `tar`, `sha256sum`, and PostgreSQL 17 client tools installed:

```sh
set -eu
umask 077
: "${BACKUP_AGE_IDENTITY:?missing age private identity path}"
: "${BACKUP_OBJECT:?missing encrypted backup path}"
: "${SUPABASE_RESTORE_DB_URL:?missing isolated restore database URL}"

export PGSSLMODE=require
RESTORE_DIR="$(mktemp -d)"
trap 'rm -rf "$RESTORE_DIR"' EXIT

age --decrypt -i "$BACKUP_AGE_IDENTITY" \
  -o "$RESTORE_DIR/payload.tar.gz" "$BACKUP_OBJECT"
tar -xzf "$RESTORE_DIR/payload.tar.gz" -C "$RESTORE_DIR"
cd "$RESTORE_DIR"
sha256sum --check SHA256SUMS

psql "$SUPABASE_RESTORE_DB_URL" \
  --set ON_ERROR_STOP=1 \
  --single-transaction \
  --file roles.sql \
  --file schema.sql \
  --file migration-history-schema.sql \
  --command "SET session_replication_role = replica" \
  --file data.sql \
  --file migration-history-data.sql
```

The target must be empty enough for the role and schema definitions to apply without conflicts.

Before restoring the schema, remove Supabase's target-project default grants for the API roles. This prevents new objects from inheriting broader access than the source dump intended:

```sh
psql "$SUPABASE_RESTORE_DB_URL" \
  --set ON_ERROR_STOP=1 \
  --single-transaction \
  --command "ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON TABLES FROM anon, authenticated" \
  --command "ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON FUNCTIONS FROM anon, authenticated" \
  --command "ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON SEQUENCES FROM anon, authenticated"
```

Run this on the fresh Supabase target, where the `anon` and `authenticated` roles already exist. Apply equivalent, explicitly reviewed default-privilege restrictions for any other exposed schemas used by the application. The restore is not complete until grants, RLS, schema ownership, and application invariants have been inspected. Do not expose the restore target publicly before those checks pass.

## Post-restore verification

At minimum, record:

1. Database engine/version and migration-history maximum version.
2. Expected application table inventory and row-count checks for critical tables.
3. Foreign-key and unique-constraint integrity.
4. RLS enabled state and policy inventory for every application schema.
5. Runtime-role grants and ability to connect using least-privilege credentials.
6. Application health checks and representative read/write flows.
7. Time from restore start to verified application readiness.

The GitHub pull-request harness exercises a synthetic PostgreSQL split-dump, encryption/decryption, checksum verification, and isolated restore. It is not a provider-backed restore and does not establish the 15-minute RPO or one-hour RTO.

## Recovery exclusions and cautions

- Supabase Auth and Storage managed schemas are excluded by the CLI backup path. Storage object bytes are not part of a database dump. Recover these using separately validated provider-specific procedures.
- Reconfigure Auth settings, API keys, Edge Functions, Realtime publications, extensions, webhooks, and project settings on the target as required.
- If Supabase Vault or pgsodium encryption is used, retrieve and securely transfer the source project's root encryption key before pausing or deleting the source project. A database dump does not contain that key.
- Custom role passwords are not a portable backup artifact. Rotate or re-establish credentials through the approved secret-management process after restore.
- Do not claim recovery success until the isolated provider restore and application checks above have passed.

## References

- Supabase Database Backups: https://supabase.com/docs/guides/platform/backups
- Supabase CLI `db dump`: https://supabase.com/docs/reference/cli/supabase-config
- Supabase CLI backup and restore guide: https://supabase.com/docs/guides/platform/migrating-within-supabase/backup-restore
