"""A Taste performance run owns only its own browser profile."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
STABLE_NODE = Path.home() / ".local/bin/node-stable"
NODE = str(STABLE_NODE) if STABLE_NODE.exists() else shutil.which("node")


@unittest.skipUnless(NODE and os.name == "posix", "Requires Node and a POSIX process fixture")
class TasteProfileCleanupTests(unittest.TestCase):
    def test_perf_preserves_live_sibling_and_removes_stale_and_own_profiles(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            profiles = root / "profiles"
            live = profiles / f"run-{os.getpid()}"
            # This PID is outside the supported POSIX PID range.
            stale = profiles / "run-2147483647"
            live.mkdir(parents=True)
            stale.mkdir()
            sentinel = live / "sentinel"
            sentinel.write_text("preserve")

            fake = root / "chrome"
            fake.write_text(f"#!{sys.executable}\n" + r'''
import json
import os

buffer = b""
while chunk := os.read(3, 4096):
    buffer += chunk
    while b"\0" in buffer:
        message, buffer = buffer.split(b"\0", 1)
        request = json.loads(message)
        method = request["method"]
        response = {"id": request["id"], "result": {}}
        if method == "Target.createTarget":
            response["result"] = {"targetId": "fixture-target"}
        elif method == "Target.attachToTarget":
            response["result"] = {"sessionId": "fixture-session"}
        elif method not in ("Browser.getVersion", "Browser.close"):
            response = {"id": request["id"], "error": {"message": "fixture measurement stopped"}}
        os.write(4, json.dumps(response).encode() + b"\0")
        if method == "Browser.close":
            raise SystemExit(0)
''')
            fake.chmod(0o755)
            script = ROOT / "agents/skills/design-taste-frontend/scripts/perf.mjs"
            env = {**os.environ, "CHROME_PATH": str(fake)}
            env.pop("TASTE_SKILL_CHROME_PROFILE", None)
            result = subprocess.run(
                [NODE, str(script), "https://example.invalid", "--profile", str(profiles),
                 "--w", "390", "--runs", "1"],
                env=env, capture_output=True, text=True, timeout=15,
            )
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertIn("fixture measurement stopped", result.stderr)
            self.assertTrue(sentinel.is_file(), "another active profile was deleted")
            self.assertEqual(sentinel.read_text(), "preserve")
            self.assertFalse(stale.exists(), "an exited run's profile was left behind")
            self.assertEqual(list(profiles.iterdir()), [live], "own profile was not cleaned")


if __name__ == "__main__":
    unittest.main()
