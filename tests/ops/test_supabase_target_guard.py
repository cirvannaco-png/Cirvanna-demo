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

    def test_accepts_exact_staging_target_and_requires_verified_tls(self):
        env = MODULE.connection_environment(self.valid_env())
        self.assertEqual(env["PGHOST"], MODULE.EXPECTED_DATABASE_HOST)
        self.assertEqual(env["PGSSLMODE"], "verify-full")
        self.assertNotIn("STAGING_DATABASE_URL", env)

    def test_rejects_unverified_tls_mode(self):
        env = self.valid_env()
        env["STAGING_DATABASE_URL"] = env["STAGING_DATABASE_URL"].replace(
            "sslmode=verify-full", "sslmode=require"
        )
        with self.assertRaisesRegex(ValueError, "sslmode=verify-full"):
            MODULE.connection_environment(env)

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
        with self.assertRaisesRegex(ValueError, "sslmode=verify-full"):
            MODULE.connection_environment(env)

    def test_rejects_wrong_database(self):
        env = self.valid_env()
        env["STAGING_DATABASE_URL"] = env["STAGING_DATABASE_URL"].replace(
            "/postgres?", "/other?"
        )
        with self.assertRaisesRegex(ValueError, "expected database"):
            MODULE.connection_environment(env)

    def test_rejects_nonstandard_port(self):
        env = self.valid_env()
        env["STAGING_DATABASE_URL"] = env["STAGING_DATABASE_URL"].replace(
            ":5432/", ":6543/"
        )
        with self.assertRaisesRegex(ValueError, "port 5432"):
            MODULE.connection_environment(env)

    def test_rejects_duplicate_tls_parameters(self):
        env = self.valid_env()
        env["STAGING_DATABASE_URL"] += "&sslmode=require"
        with self.assertRaisesRegex(ValueError, "sslmode=verify-full"):
            MODULE.connection_environment(env)

    def test_rejects_unreviewed_connection_options(self):
        env = self.valid_env()
        env["STAGING_DATABASE_URL"] += "&hostaddr=192.0.2.10"
        with self.assertRaisesRegex(ValueError, "sslmode=verify-full"):
            MODULE.connection_environment(env)

    def test_provisioning_sql_fails_closed_on_unsafe_runtime_role_postconditions(self):
        sql = MODULE.SQL_FILE.read_text(encoding="utf-8")
        self.assertIn("DO $verify$", sql)
        self.assertIn("login_role.rolbypassrls", sql)
        self.assertIn("login_role.rolsuper", sql)
        self.assertIn("membership.inherit_option", sql)
        self.assertIn("membership.set_option", sql)
        self.assertIn("membership.admin_option", sql)
        self.assertIn("relation.relowner = login_role.oid", sql)
        self.assertIn("Runtime LOGIN role has unexpected membership", sql)
        self.assertIn("cirvanna_asset_service_login", sql)
        self.assertIn("asset_service_app", sql)
        self.assertIn("asset_service_service", sql)
        self.assertIn("all four interactive password prompts succeed", sql)

    def test_removes_libpq_host_service_tls_and_session_overrides(self):
        env = self.valid_env()
        inherited = {
            "PGHOSTADDR": "192.0.2.10",
            "PGSERVICE": "production",
            "PGSERVICEFILE": "/tmp/production-service.conf",
            "PGSSLROOTCERT": "/tmp/untrusted-root.crt",
            "PGSSLCRL": "/tmp/revoked.crl",
            "PGSSLCRLDIR": "/tmp/crl-dir",
            "PGSSLCERT": "/tmp/client.crt",
            "PGSSLKEY": "/tmp/client.key",
            "PGOPTIONS": "-c role=postgres -c search_path=public",
            "PGCHANNELBINDING": "disable",
            "PGTARGETSESSIONATTRS": "any",
            "PGGSSENCMODE": "prefer",
        }
        env.update(inherited)
        guarded = MODULE.connection_environment(env)
        for key in inherited:
            if key != "PGGSSENCMODE":
                self.assertNotIn(key, guarded, key)
        self.assertEqual(guarded["PGHOST"], MODULE.EXPECTED_DATABASE_HOST)
        self.assertEqual(guarded["PGSSLMODE"], "verify-full")
        self.assertEqual(guarded["PGGSSENCMODE"], "disable")


if __name__ == "__main__":
    unittest.main()
