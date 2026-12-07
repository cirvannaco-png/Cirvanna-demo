from pathlib import Path
import subprocess
import unittest


class Rel10NeonPitrRecoveryContractTests(unittest.TestCase):
    def test_shell_contract_fails_closed_and_creates_only_zero_compute_branch(self):
        root = Path(__file__).resolve().parents[2]
        script = root / "tests" / "ops" / "test_neon_pitr_recovery_branch.sh"
        result = subprocess.run(
            ["bash", str(script)],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        self.assertEqual(
            result.returncode,
            0,
            msg=f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}",
        )


if __name__ == "__main__":
    unittest.main()
