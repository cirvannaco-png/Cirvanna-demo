from pathlib import Path
import unittest


class Rel10FreeRenderManifestTests(unittest.TestCase):
    def setUp(self):
        self.manifest = Path(__file__).resolve().parents[2] / "render.rel10-free.yaml"
        self.content = self.manifest.read_text(encoding="utf-8")

    def test_manifest_targets_only_existing_catalog_service(self):
        self.assertEqual(self.content.count("  - type: web"), 1)
        self.assertIn("name: cirvanna-catalog-staging-bpqz", self.content)
        self.assertIn("repo: https://github.com/cirvannaco-png/Cirvanna-demo", self.content)
        self.assertNotIn("cirvanna-intelligence-staging", self.content)

    def test_manifest_is_free_mainline_and_manual_deploy_only(self):
        self.assertIn("branch: main", self.content)
        self.assertIn("region: frankfurt", self.content)
        self.assertIn("plan: free", self.content)
        self.assertNotIn("plan: starter", self.content)
        self.assertIn("autoDeploy: false", self.content)
        self.assertIn("healthCheckPath: /ready", self.content)

    def test_production_schema_and_secret_boundaries_are_preserved(self):
        self.assertIn("key: CATALOG_ENVIRONMENT\n        value: production", self.content)
        self.assertIn('key: CATALOG_AUTO_CREATE_SCHEMA\n        value: "false"', self.content)
        for key in (
            "CATALOG_DATABASE_URL",
            "CATALOG_READ_TOKEN",
            "CATALOG_WRITE_TOKEN",
            "CIL_GATEWAY_URL",
            "CIL_CATALOG_SERVICE_TOKEN",
        ):
            self.assertIn(f"key: {key}\n        sync: false", self.content)
        self.assertNotIn("generateValue:", self.content)


if __name__ == "__main__":
    unittest.main()
