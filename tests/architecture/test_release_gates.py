from __future__ import annotations

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from validate_release_gates import validate_release_gates


class ReleaseGateValidationTests(unittest.TestCase):
    def setUp(self):
        self.document = json.loads(
            (ROOT / "docs" / "release" / "release-gates.json").read_text(encoding="utf-8")
        )

    def test_repository_registry_is_structurally_valid(self):
        self.assertEqual(validate_release_gates(self.document), [])

    def test_fixed_acceptance_denominator_remains_23(self):
        self.assertEqual(len(self.document["gates"]), 23)
        self.assertEqual(
            [gate["id"] for gate in self.document["gates"]],
            [f"REL-{number:02d}" for number in range(1, 24)],
        )

    def test_rel_01_requires_strict_source_lineage(self):
        rel01 = next(gate for gate in self.document["gates"] if gate["id"] == "REL-01")
        self.assertIn("audit_source_lineage.py", rel01["acceptance"])
        self.assertIn("strict mode", rel01["acceptance"])
        self.assertIn("--allow-unreconciled", rel01["acceptance"])

    def test_passed_gate_requires_evidence_and_exact_commit(self):
        document = copy.deepcopy(self.document)
        document["gates"][0]["status"] = "passed"
        # Evidence refs on the real REL-01 gate are intentional; clear them here
        # so this negative test isolates the missing-evidence validation path.
        document["gates"][0]["evidence_refs"] = []
        errors = validate_release_gates(document)
        self.assertTrue(any("evidence_refs" in error for error in errors))
        self.assertTrue(any("verified_commit" in error for error in errors))

    def test_passed_gate_accepts_evidence_and_full_sha(self):
        document = copy.deepcopy(self.document)
        document["gates"][0].update({
            "status": "passed",
            "evidence_refs": ["https://github.com/example/actions/runs/123"],
            "verified_commit": "a" * 40,
        })
        self.assertEqual(validate_release_gates(document), [])

    def test_appearance_deletion_reconciliation_fails_closed_without_provider_credentials(self):
        workflow = (
            ROOT / ".github" / "workflows" / "appearance-deletion-reconciliation.yml"
        ).read_text(encoding="utf-8")
        self.assertIn("APPEARANCE_SERVICE_URL", workflow)
        self.assertIn("APPEARANCE_SERVICE_TOKEN", workflow)
        self.assertIn("::error::", workflow)
        self.assertGreaterEqual(workflow.count("exit 1"), 2)
        self.assertNotIn("exit 0", workflow)
        self.assertIn('curl --fail-with-body', workflow)
        self.assertIn('POST "${base}/internal/v1/deletions/process?limit=100"', workflow)

    def test_ready_release_with_open_required_gate_is_invalid(self):
        document = copy.deepcopy(self.document)
        document["release_status"] = "ready"
        self.assertTrue(any("cannot be ready" in error for error in validate_release_gates(document)))

    def test_duplicate_gate_ids_are_rejected(self):
        document = copy.deepcopy(self.document)
        document["gates"][1]["id"] = document["gates"][0]["id"]
        self.assertTrue(any("must be unique" in error for error in validate_release_gates(document)))


if __name__ == "__main__":
    unittest.main()
