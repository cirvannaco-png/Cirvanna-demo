# REL-02 cost-avoidance recovery path: Supabase Free + Cloudflare R2

**Status:** implementation candidate; provider setup and real-data backup are not yet verified.  
**Scope:** Supabase PostgreSQL database only. This does not back up Supabase Storage object bytes, Render service state, external provider data, or secrets.

## Cost-avoidance design

The existing Supabase staging database is on the Free plan in Frankfurt. A read-only size query measured the current database at **12,285,619 bytes (about 12 MB)**.

Supabase recommends regular logical exports and off-site backups for Free-tier projects. Managed daily backups are included on Pro, Team, and Enterprise; PITR is a paid add-on requiring at least Small compute. This design avoids those paid Supabase features and avoids upgrading the existing Render service.

GitHub Actions standard runners are free for public repositories, but GitHub Free has a 500 MB Actions artifact-storage allowance. Therefore, the backup payload is not retained as a GitHub artifact. The public repository's standard runner performs the job, while the encrypted payload is stored in a separate private Cloudflare R2 bucket.

Cloudflare R2's published Standard free allowance is 10 GB-month storage, 1 million Class A operations and 10 million Class B operations per month, with no egress fee. The current database's uncompressed upper-bound storage over seven days at 15-minute intervals is approximately 8.26 GB (672 snapshots × 12,285,619 bytes), before PostgreSQL custom-format compression. The workflow enforces a 9,000,000,000-byte ceiling on the Cirvanna backup prefix and refuses uploads that would exceed it. This design assumes a dedicated R2 account with no other material R2 usage; the account-wide allowance is shared with other R2 workloads. If the database grows or account usage consumes the headroom, the workflow fails closed rather than intentionally crossing the ceiling.

This is a best-effort customer-operated logical backup, not a free equivalent of managed PITR. A 15-minute cron schedule does not guarantee a 15-minute RPO; GitHub scheduling, queue delay, network failure and job duration must be measured.

## Provider setup required

Cloudflare is not connected to this workspace, so account creation, bucket creation and token generation must be completed by the account owner.

1. In the Cloudflare Dashboard, open **Storage & databases → R2** and create a Standard-storage bucket named `cirvanna-db-backups`. Keep public access disabled. Use a dedicated Cloudflare account for this backup workload where possible.
2. Create an R2 API token with **Object Read & Write** permissions, scoped to this bucket only. Retain its Access Key ID and Secret Access Key securely.
3. Record the account's S3 endpoint, `https://<ACCOUNT_ID>.r2.cloudflarestorage.com`, and the exact bucket name.
4. Generate an age key pair on the recovery owner's trusted device. Store the age private identity offline in a secure password manager or encrypted recovery vault. The public recipient can be stored as a GitHub Actions secret.
5. In the GitHub repository's **Settings → Secrets and variables → Actions**, add these repository secrets:
   - `CIRVANNA_SUPABASE_DB_URL`: Supabase PostgreSQL Session Pooler URI for IPv4 runner compatibility; use a database connection URI, not an API service-role key. The workflow requires TLS.
   - `CIRVANNA_BACKUP_AGE_RECIPIENT`: age public recipient corresponding to the offline private identity.
   - `CIRVANNA_R2_ENDPOINT`: account S3 endpoint URL.
   - `CIRVANNA_R2_BUCKET`: `cirvanna-db-backups` (or the exact bucket created).
   - `CIRVANNA_R2_ACCESS_KEY_ID`: R2 token Access Key ID.
   - `CIRVANNA_R2_SECRET_ACCESS_KEY`: R2 token Secret Access Key.

After the six secrets are configured, add the repository variable `CIRVANNA_BACKUP_ENABLED=true`. Until this explicit switch is enabled, the scheduled/manual backup job remains skipped; the pull-request restore harness still runs.

Do not place any secret value in Git, workflow YAML, issues, PR comments, or logs.

## Backup workflow

`.github/workflows/cirvanna-supabase-backup.yml` runs every 15 minutes and supports manual dispatch. Pull requests run a separate isolated PostgreSQL backup/encryption/decryption/restore harness without accessing provider credentials.

The scheduled workflow:
1. Uses PostgreSQL 17 client tooling to create a custom-format `pg_dump` archive with ownership and ACL restoration disabled.
2. Checks the archive with `pg_restore --list`.
3. Creates a manifest and SHA-256 checksum, packages them with the dump, and tests age encryption/decryption byte-for-byte using an ephemeral key.
4. Encrypts the package to the configured age recipient before any remote upload.
5. Lists only the dedicated `cirvanna/postgres/` R2 prefix, removes objects older than seven days, and totals the remaining object sizes.
6. Refuses to upload if the new encrypted object would take that prefix above 9,000,000,000 bytes.
7. Uploads one encrypted object to R2, downloads it again, and verifies byte-for-byte equality.
8. Removes local plaintext files from the ephemeral runner.

The R2 token is scoped to the dedicated bucket. The workflow requires list, put, get and delete permissions for objects in that bucket. It does not change bucket-level lifecycle configuration or delete objects outside the Cirvanna prefix.

## Operator restore procedure

1. Retrieve the selected encrypted object from the private R2 bucket and verify its object key and expected backup timestamp.
2. On a trusted recovery workstation, decrypt with the offline age identity:
   `age --decrypt -i /secure/path/cirvanna-backup.agekey -o payload.tar.gz cirvanna-postgres-backup.tar.gz.age`.
3. Extract the package, then verify the dump checksum:
   `sha256sum --check database.dump.sha256`.
4. Inspect the archive:
   `pg_restore --list database.dump`.
5. Restore only into a fresh, isolated PostgreSQL target with compatible PostgreSQL major version and required extensions. Never point a recovery drill at the live staging or production database.
6. Run application-specific row-count, foreign-key, uniqueness, CAL immutability, order/payment/inventory, RLS, and migration-version checks. Record source backup timestamp, restore start/end, data checks, operator, and exact application commit.

A plain PostgreSQL container smoke test is not equivalent to a Supabase restore: Supabase-managed roles, extensions, Auth state, Storage object bytes, and provider-specific behavior require separate treatment. Custom role passwords are not part of database backups and must be provisioned through the approved secret/identity process after restoration.

## Acceptance limits and fail-closed rules

- The 9 GB guard measures only the Cirvanna backup prefix. Use a dedicated R2 account or verify that all other account usage leaves sufficient room under the 10 GB-month free allowance.
- The cleanup runs only when a backup job runs. If scheduled execution stops, old objects remain until a later successful run; the stored prefix remains subject to the 9 GB ceiling on the next upload.
- The free tier is an allowance, not an unconditional no-charge guarantee. The job refuses uploads above its configured prefix ceiling, but account-wide usage and provider policy changes must still be monitored.
- GitHub scheduled workflows are best-effort. Queue delays and failed runs can exceed 15 minutes; cron frequency is not an RPO guarantee.
- No external alert delivery is configured. Configure and test an owner notification route before relying on this operationally.
- Do not mark REL-02, REL-03, REL-10, or REL-16 passed from this workflow alone. REL-02 still requires an approved, verified hosting and recovery-ownership baseline; REL-03 requires isolated Supabase-compatible restore and application data invariants; REL-10 requires measured recovery and operational drills; REL-16 requires the full canonical deployment and recovery proof.

## Work remaining before this route can be relied on

1. Create the private R2 bucket and bucket-scoped token; add the six repository secrets.
2. Run a manual backup and verify the object exists, the encrypted download matches, and the offline age identity decrypts the package.
3. Restore into an isolated compatible PostgreSQL target and run application-level integrity checks.
4. Measure repeated backup age and restoration duration. If the 15-minute RPO or one-hour RTO is missed, record the actual result and do not claim the target.
5. Confirm the account-wide R2 usage remains below its free allowance and test owner notification on a failed backup.
6. Revisit the REL-02 approved infrastructure baseline and release-gate acceptance with the repository owner before changing any paid-plan requirement to a Free-tier design.


## Merged implementation and CI evidence

- PR #414 merged to main as `d7a26ceb904161be43d2fb81a26c1a9640fa8284`.
- The PR was based on main commit `a4fc011ead1655a4e3126bef2d5d6da405b41766`; main advanced independently with REL-10 evidence while the PR was open. The PR remained mergeable/clean, changed only the two REL-02 files, and merged without force-push or branch deletion.
- PR-head Architecture Validation run `47759617072` passed, including source ownership, import-boundary, deployment inventory, rollback evidence, release-gate registry, architecture tests, Intelligence Layer contract tests, and secret scanning.
- PR-head isolated PostgreSQL dump/encryption/decryption/restore harness run `47759617140` passed. It verified restored test rows and the unique constraint in a separate disposable database. This is a generic PostgreSQL harness, not a Supabase managed-project restore.
- Exact-main Architecture Validation run `47759747059` passed on merge commit `d7a26ceb904161be43d2fb81a26c1a9640fa8284`.
- The scheduled/manual provider job is guarded by repository variable `CIRVANNA_BACKUP_ENABLED=true`; the change does not enable it. Cloudflare R2 account/bucket/token, the six repository secrets, and the activation variable have not been configured or verified in this workstream.
- No Supabase or Render billing, database, schema, role, credential, or deployment mutation occurred. No paid resources were provisioned. The 15-minute RPO and one-hour RTO remain targets, not measured service levels.
- REL-02 remains `in_progress`; this implementation does not satisfy the existing paid-plan/budget acceptance until the repository owner explicitly approves a revised no-cost baseline and the provider setup is verified.
