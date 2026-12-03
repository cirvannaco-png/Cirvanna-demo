import importlib.util
import unittest
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[2] / "scripts/ops/provision_supabase_staging_logins.py"
SPEC = importlib.util.spec_from_file_location("provision_guard", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)

class SupabaseTargetGuardTests(unittest.TestCase):
    def valid_env(self):
        return {
            "CIRVANNA_EXPECTED_SUPABASE_PROJECT_REF": MODULE.EXPECTED_PROJECT_REF,
            "STAGING_DATABASE_URL": (
                "postgresql://operator:placeholder-secret@"
                + MODULE.EXPECTED_DATABASE_HOST
                + ":5432/postgres?sslmode=verify-full"
            ),
        }

    def test_accepts_exact_staging_target_and_requires_tls(self):
        env = MODULE.connection_environment(self.valid_env())
        self.assertEqual(env["PGHOST"], MODULE.EXPECTED_DATABASE_HOST)
        self.assertEqual(env["PGSSLMODE"], "verify-full")
        self.assertNotIn("STAGING_DATABASE_URL", env)

    def test_rejects_wrong_project_ref(self):
        env = self.valid_env()
        env["CIRVANNA_EXPECTED_SUPABASE_PROJECT_REF"] = "another-project"
        with self.assertRaisesRegex(ValueError, "expected project ref"):
            MODULE.connection_environment(env)

    def test_rejects_wrong_database_host(self):
        env = self.valid_env()
        env["STAGING_DATABASE_URL"] = env["STAGING_DATABASE_URL"].replace(
            MODULE.EXPECTED_DATABASE_HOST, "db.production.supabase.co"
        )
        with self.assertRaisesRegex(ValueError, "host"):
            MODULE.connection_environment(env)

    def test_rejects_missing_tls(self):
        env = self.valid_env()
        env["STAGING_DATABASE_URL"] = env["STAGING_DATABASE_URL"].replace(
            "?sslmode=verify-full", ""
        )
        with self.assertRaisesRegex(ValueError, "TLS"):
            MODULE.connection_environment(env)

    def test_rejects_wrong_database(self):
        env = self.valid_env()
        env["STAGING_DATABASE_URL"] = env["STAGING_DATABASE_URL"].replace(
            "/postgres?", "/other?"
        )
        with self.assertRaisesRegex(ValueError, "expected database"):
            MODULE.connection_environment(env)

if __name__ == "__main__":
    unittest.main()
