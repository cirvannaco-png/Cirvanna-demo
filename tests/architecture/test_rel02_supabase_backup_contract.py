import importlib.util
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
MODULE_PATH = ROOT / "scripts" / "ops" / "validate_supabase_backup_url.py"
SPEC = importlib.util.spec_from_file_location("backup_url_guard", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class SupabaseBackupTlsGuardTests(unittest.TestCase):
    def test_accepts_postgres_uri_without_override_when_workflow_sets_require(self):
        MODULE.validate_database_url("postgresql://backup:dummy-password@pooler.example:6543/postgres")

    def test_accepts_explicit_secure_tls_modes(self):
        for mode in ("require", "verify-ca", "verify-full"):
            with self.subTest(mode=mode):
                MODULE.validate_database_url(
                    f"postgresql://backup:dummy-password@pooler.example/postgres?sslmode={mode}"
                )

    def test_rejects_tls_downgrade_modes(self):
        for mode in ("disable", "allow", "prefer"):
            with self.subTest(mode=mode):
                with self.assertRaisesRegex(ValueError, "insecure TLS mode"):
                    MODULE.validate_database_url(
                        f"postgresql://backup:dummy-password@pooler.example/postgres?sslmode={mode}"
                    )

    def test_rejects_case_variant_tls_downgrade_parameter(self):
        with self.assertRaisesRegex(ValueError, "insecure TLS mode"):
            MODULE.validate_database_url(
                "postgresql://backup:dummy-password@pooler.example/postgres?SSLMode=disable"
            )

    def test_rejects_percent_encoded_tls_downgrade_parameter_name(self):
        with self.assertRaisesRegex(ValueError, "insecure TLS mode"):
            MODULE.validate_database_url(
                "postgresql://backup:dummy-password@pooler.example/postgres?ssl%6Dode=disable"
            )

    def test_rejects_empty_tls_mode(self):
        with self.assertRaisesRegex(ValueError, "insecure TLS mode"):
            MODULE.validate_database_url(
                "postgresql://backup:dummy-password@pooler.example/postgres?sslmode="
            )

    def test_rejects_duplicate_sslmode_parameters(self):
        with self.assertRaisesRegex(ValueError, "duplicate sslmode"):
            MODULE.validate_database_url(
                "postgresql://backup:dummy-password@pooler.example/postgres?sslmode=require&sslmode=disable"
            )

    def test_rejects_non_postgres_or_hostless_urls(self):
        for value in ("https://example.com/db", "postgresql:///postgres", ""):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    MODULE.validate_database_url(value)

    def test_rejects_malformed_authority_without_exposing_uri(self):
        with self.assertRaisesRegex(ValueError, "malformed"):
            MODULE.validate_database_url("postgresql://[invalid-authority/postgres")

    def test_workflow_uses_supabase_filtered_split_dumps_and_restore_verification(self):
        workflow = (ROOT / ".github" / "workflows" / "cirvanna-supabase-backup.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn("uses: actions/checkout@v4", workflow)
        self.assertIn("uses: supabase/setup-cli@v3", workflow)
        self.assertIn("version: 3.0.0", workflow)
        self.assertEqual(workflow.count("uses: supabase/setup-cli@v3"), 2)
        self.assertIn("supabase db dump --help", workflow)
        self.assertIn("python3 scripts/ops/validate_supabase_backup_url.py", workflow)
        self.assertIn("export PGSSLMODE=require", workflow)
        self.assertIn("--role-only", workflow)
        self.assertIn("--remote=\"$SUPABASE_DB_URL\"", workflow)
        self.assertIn("--schema supabase_migrations", workflow)
        self.assertIn("migration-history-data.sql", workflow)
        self.assertIn("SHA256SUMS", workflow)
        self.assertIn("scope=application-schema-data-roles-and-migration-history", workflow)
        self.assertNotIn("pg_dump --format=custom", workflow)
        self.assertNotIn("database_size_bytes=", workflow)
        self.assertIn("SELECT count(*) FROM supabase_migrations.schema_migrations", workflow)
        self.assertIn("SELECT count(*) FROM pg_roles", workflow)
        self.assertIn("SET session_replication_role = replica", workflow)
        self.assertNotIn('-c "CREATE ROLE cirvanna_restore_smoke NOLOGIN;"', workflow)

        runbook = (ROOT / "docs" / "operations" / "rel02-supabase-logical-backup-restore.md").read_text(
            encoding="utf-8"
        )
        for object_type in ("TABLES", "FUNCTIONS", "SEQUENCES"):
            self.assertIn(
                f"ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON {object_type} FROM anon, authenticated",
                runbook,
            )
        self.assertLess(
            runbook.index("ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON TABLES"),
            runbook.index("--file roles.sql"),
        )
        self.assertLess(
            workflow.index("age -r \"$BACKUP_AGE_RECIPIENT\""),
            workflow.index('aws s3 cp "$BACKUP_DIR/cirvanna-postgres-backup.tar.gz.age"'),
        )


if __name__ == "__main__":
    unittest.main()
