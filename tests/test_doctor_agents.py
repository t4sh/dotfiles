from __future__ import annotations

import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
EXPECTED_CHECKS = (
    "agent-clients-check",
    "codex-rtk-check",
    "claude-rtk-check",
    "claude-rulebook-check",
)


class DoctorAgentsTests(unittest.TestCase):
    def run_fixture(
        self,
        failures: tuple[str, ...] = (),
        deferred: tuple[str, ...] = (),
    ) -> subprocess.CompletedProcess[str]:
        with tempfile.TemporaryDirectory(prefix="doctor-agents-") as directory:
            temp = Path(directory)
            calls = temp / "calls"
            make = temp / "make"
            make.write_text(
                "#!/usr/bin/env python3\n"
                "import os, sys\n"
                "target = sys.argv[-1]\n"
                "with open(os.environ['DOCTOR_AGENTS_CALLS'], 'a') as f:\n"
                "    f.write(target + '\\n')\n"
                "if target in os.environ.get('DOCTOR_AGENTS_FAILURES', '').split(','):\n"
                "    print('fixture-failure', file=sys.stderr)\n"
                "    raise SystemExit(3)\n"
                "if target in os.environ.get('DOCTOR_AGENTS_DEFERRED', '').split(','):\n"
                "    print('Claude startup hook check deferred: CLI unavailable')\n"
                "    raise SystemExit(0)\n"
                "print('fixture-ok')\n"
            )
            make.chmod(0o755)
            env = os.environ.copy()
            env["PATH"] = f"{temp}{os.pathsep}{env['PATH']}"
            env["DOCTOR_AGENTS_CALLS"] = str(calls)
            env["DOCTOR_AGENTS_FAILURES"] = ",".join(failures)
            env["DOCTOR_AGENTS_DEFERRED"] = ",".join(deferred)
            result = subprocess.run(
                ["bash", str(ROOT / "bin/dot"), "doctor", "agents"],
                cwd=ROOT,
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(calls.read_text().splitlines(), list(EXPECTED_CHECKS))
            return result

    def test_agent_doctor_runs_all_checks_and_passes(self) -> None:
        result = self.run_fixture()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Agent setup checks passed.", result.stdout)
        self.assertEqual(result.stdout.count("fixture-ok"), len(EXPECTED_CHECKS))

    def test_agent_doctor_reports_each_failure_and_continues(self) -> None:
        result = self.run_fixture(("agent-clients-check", "claude-rtk-check"))
        self.assertEqual(result.returncode, 1)
        self.assertIn("Instruction bridges failed (exit 3)", result.stdout)
        self.assertIn("run make link, then rerun make doctor-agents", result.stdout)
        self.assertIn("Claude RTK hook failed (exit 3)", result.stdout)
        self.assertIn("make restore-claude-rtk, then rerun make doctor-agents", result.stdout)
        self.assertIn("Agent setup checks found 2 incomplete check(s).", result.stdout)
        self.assertEqual(result.stdout.count("fixture-ok"), 2)

    def test_help_documents_agent_mode(self) -> None:
        result = subprocess.run(
            ["bash", str(ROOT / "scripts/doctor.sh"), "--help"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0)
        self.assertIn("usage: doctor.sh [agents] [--strict]", result.stdout)
        self.assertIn("RTK/rulebook hooks", result.stdout)

    def test_missing_claude_cli_is_reported_as_deferred(self) -> None:
        result = self.run_fixture(deferred=("claude-rulebook-check",))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Claude rulebook hook deferred", result.stdout)
        self.assertIn("Agent setup checks passed with 1 deferred check(s).", result.stdout)
        self.assertNotIn("✓ Claude rulebook hook", result.stdout)


if __name__ == "__main__":
    unittest.main()
