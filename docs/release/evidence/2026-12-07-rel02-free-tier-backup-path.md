# REL-02 cost-avoidance recovery path: Supabase Free logical backups

**Status:** implementation candidate; not yet enabled or operationally verified.  
**Scope:** Supabase PostgreSQL database only. This does not back up Supabase Storage object bytes, Render service state, external provider data, or secrets.

## Why this route

Supabase documents that Free-tier projects should regularly export their data with the Supabase CLI and maintain off-site backups. Supabase's managed daily backups are provided on Pro, Team, and Enterprise. PITR is a separate paid add-on and requires at least Small compute. The Free-tier workaround is therefore a customer-operated logical backup, not a free substitute for managed PITR.

This design keeps the existing Frankfurt Supabase project and avoids creating another managed database or reusing Midas resources. It also avoids enabling a paid Render plan. It does **not** claim the original 15-minute RPO or one-hour RTO until measured.

## Backup workflow

`.github/workflows/cirvanna-supabase-backup.yml` runs on a 15-minute schedule and supports manual dispatch. Pull requests run a separate isolated PostgreSQL backup/encryption/decryption/restore harness without accessing Supabase credentials.

Required GitHub Actions repository secrets:

- `CIRVANNA_SUPABASE_DB_URL`: PostgreSQL connection URI for the Cirvanna staging database. Prefer the Supabase **Session Pooler** connection string for IPv4 runner compatibility; do not use the transaction pooler for `pg_dump`. Use the database connection string, not a service-role API key. TLS is required by the workflow.
- `CIRVANNA_BACKUP_AGE_RECIPIENT`: age public recipient (the corresponding private identity must be retained offline by the recovery owner).

The workflow:
1. Uses PostgreSQL 17 client tooling to create a custom-format `pg_dump` archive with ownership and ACL restoration disabled.
2. Checks the archive directory listing with `pg_restore --list`.
3. Performs an ephemeral age encrypt/decrypt byte-for-byte smoke check.
4. Encrypts the real archive to the configured age recipient.
5. Uploads only the encrypted archive, SHA-256 checksum, and non-sensitive metadata as a repository-scoped GitHub Actions artifact with 30-day retention.
6. Deletes the plaintext archive before artifact upload.

The repository is public, so treat workflow metadata and artifact names as public. The backup payload itself is age-encrypted before upload; access to the private age identity must remain outside the repository and outside workflow logs. No database writes, schema changes, credential creation, project cloning, or production deployment are performed.

## Operator restore procedure

1. Retrieve the encrypted artifact from the repository's Actions run and verify its SHA-256 checksum.
2. On a trusted recovery workstation, decrypt with the offline age identity:
   `age --decrypt -i /secure/path/cirvanna-backup.agekey -o database.dump cirvanna-postgres.dump.age`.
3. Inspect the archive before restoring:
   `pg_restore --list database.dump`.
4. Restore only into a fresh, isolated PostgreSQL target with compatible PostgreSQL major version and required extensions. Never point a recovery drill at the live staging or production database.
5. Use `pg_restore --no-owner --no-acl --exit-on-error --clean --if-exists --dbname="$ISOLATED_RESTORE_DATABASE_URL" database.dump` only after independently verifying that the target is disposable and isolated.
6. Run application-specific row-count, foreign-key, uniqueness, CAL immutability, order/payment/inventory, RLS, and migration-version checks. Record the source backup timestamp, restore start/end, data checks, operator, and exact application commit.

A plain PostgreSQL container smoke test is not equivalent to a Supabase restore: Supabase-managed roles, extensions, Auth state, Storage object bytes, and provider-specific behavior require separate treatment. Custom role passwords are not part of database backups and must be provisioned through the approved secret/identity process after restoration.

## Acceptance limits and fail-closed rules

- GitHub scheduled workflows are best-effort; queue delays, runner availability, artifact quotas, and job failures can exceed 15 minutes. A 15-minute cron expression is not an RPO guarantee.
- GitHub artifact retention is 30 days in this implementation. Download and replicate encrypted artifacts to a second independently controlled location before retention expiry if longer retention is required.
- Actions artifacts are stored with the repository's Actions data; they are not a second independent archival provider. The encrypted payload protects database contents, but provider/account compromise remains a correlated risk.
- No external alert delivery is configured by this workflow. Configure and test an owner notification route before relying on it operationally.
- Do not place plaintext dumps, database URLs, age private identities, customer data, or restore credentials in Git, logs, workflow artifacts, or pull-request comments.
- If either required secret is absent, the workflow fails before connecting to the database.
- Do not mark REL-02, REL-03, REL-10, or REL-16 passed from this workflow alone. REL-02 still requires an approved, verified hosting plan and recovery ownership baseline; REL-03 requires isolated restore and application data invariants; REL-10 requires measured recovery and operational drills; REL-16 requires the full canonical deployment and recovery proof.

## Work remaining before this route can be relied on

1. Add the two repository secrets using the repository's secure Settings UI.
2. Run a manual backup and verify artifact upload, checksum, retention, and successful decryption using the recovery owner's offline identity.
3. Restore into an isolated compatible PostgreSQL target and run application-level integrity checks.
4. Measure repeated backup age and restoration duration. If the 15-minute RPO or one-hour RTO is missed, record the actual result and do not claim the target.
5. Confirm an independent second storage location and alert delivery; Actions artifacts alone are not durable long-term archival storage.
6. Revisit the REL-02 approved infrastructure baseline and release-gate acceptance with the repository owner before changing any paid-plan requirement to a Free-tier design.
