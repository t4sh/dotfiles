"""Verify Elyx's selective preference capture, merge and private boundary."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/elyx-settings.py"


class ElyxSettingsTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.home = self.root / "home"
        self.support = self.home / "Library/Application Support/Elyx"
        self.support.mkdir(parents=True)
        self.editor = self.support / "settings-api.json"
        self.agent = self.support / "pi-agent-api.json"
        self.snapshot = self.root / "snapshot.json"

    def run_helper(self, action, kind="editor", public=False):
        env = os.environ.copy()
        env["DOTFILES_PUBLIC_SNAPSHOT"] = "1" if public else "0"
        return subprocess.run(
            [sys.executable, "-B", str(SCRIPT), action, "--kind", kind,
             "--snapshot", str(self.snapshot), "--home", str(self.home)],
            env=env, capture_output=True, text=True, timeout=10
        )

    def test_editor_capture_restore_and_default_reset(self):
        settings = {"showAllFiles": True, "canvasAppearance": "dark",
                    "canvasBackgrounds": {"editor": "dots"}, "pixelGrid": True}
        self.editor.write_text(json.dumps({**settings, "device": "local",
                                           "featureFlagOverrides": {"remoteJets": True}}))
        self.assertEqual(self.run_helper("capture", public=True).returncode, 0)
        self.assertEqual(json.loads(self.snapshot.read_text()), settings)
        self.editor.write_text(json.dumps({"pixelGrid": False, "openFilesInNewTab": False,
                                           "device": "replacement", "isDebug": False}))
        self.assertEqual(self.run_helper("preflight").returncode, 0)
        self.assertEqual(self.run_helper("restore").returncode, 0)
        self.assertEqual(json.loads(self.editor.read_text()),
                         {**settings, "device": "replacement", "isDebug": False})
        self.assertEqual(self.run_helper("check").returncode, 0)
        self.snapshot.write_text("{}")
        self.assertEqual(self.run_helper("restore").returncode, 0)
        self.assertEqual(json.loads(self.editor.read_text()),
                         {"device": "replacement", "isDebug": False})

    def test_private_agent_capture_and_merge(self):
        preference = {"model": {"provider": "openai-codex", "modelId": "gpt-example"},
                      "thinkingLevel": "high"}
        self.agent.write_text(json.dumps({"newSessionConfig": {**preference, "other": "local"},
                                          "credentials": "fixture-only"}))
        self.assertEqual(self.run_helper("capture", "agent").returncode, 0)
        self.assertEqual(json.loads(self.snapshot.read_text()),
                         {"newSessionConfig": preference})
        restored = {"newSessionConfig": {"model": {"provider": "anthropic",
                                                   "modelId": "claude-example"},
                                        "other": "replacement"}, "credentials": "keep"}
        self.agent.write_text(json.dumps(restored))
        self.assertEqual(self.run_helper("restore", "agent").returncode, 0)
        self.assertEqual(json.loads(self.agent.read_text()),
                         {"newSessionConfig": {**preference, "other": "replacement"},
                          "credentials": "keep"})
        self.assertEqual(self.run_helper("check", "agent").returncode, 0)
        prior = self.snapshot.read_bytes()
        for action in ("capture", "restore", "audit"):
            self.assertNotEqual(self.run_helper(action, "agent", public=True).returncode, 0)
        self.assertEqual(self.snapshot.read_bytes(), prior)
        self.agent.write_text('{"newSessionConfig":{"model":{"provider":"custom","modelId":"local"}}}')
        self.assertEqual(self.run_helper("capture", "agent").returncode, 4)
        self.assertEqual(self.snapshot.read_bytes(), prior)

    def test_invalid_or_missing_capture_retains_previous_snapshot(self):
        self.snapshot.write_text('{"pixelGrid": true}\n')
        prior = self.snapshot.read_bytes()
        self.assertEqual(self.run_helper("capture").returncode, 3)
        self.editor.write_text('{"pixelGrid": "unexpected"}')
        self.assertNotEqual(self.run_helper("capture").returncode, 0)
        self.assertEqual(self.snapshot.read_bytes(), prior)
        self.editor.write_text('{"canvasBackgrounds": {"internal": "none"}}')
        self.assertNotEqual(self.run_helper("capture").returncode, 0)
        self.assertEqual(self.snapshot.read_bytes(), prior)
        self.snapshot.write_text('{"credentials": "disallowed"}')
        self.assertNotEqual(self.run_helper("audit").returncode, 0)
        self.assertNotEqual(self.run_helper("restore").returncode, 0)

    def test_restore_needs_first_launch_and_rejects_symlink(self):
        self.snapshot.write_text('{"pixelGrid": true}\n')
        self.support.rmdir()
        self.assertNotEqual(self.run_helper("restore").returncode, 0)
        self.support.mkdir()
        outside = self.root / "other.json"
        outside.write_text("{}")
        self.editor.symlink_to(outside)
        self.assertNotEqual(self.run_helper("capture").returncode, 0)
        self.assertNotEqual(self.run_helper("restore").returncode, 0)
        self.assertEqual(outside.read_text(), "{}")

    @unittest.skipUnless(sys.platform == "darwin", "Mac preference audit")
    def test_nonregular_preference_paths_rejected(self):
        self.snapshot.write_text("{}")
        os.mkfifo(self.editor)
        self.assertNotEqual(self.run_helper("capture").returncode, 0)
        self.assertNotEqual(self.run_helper("restore").returncode, 0)
        self.assertEqual(self.snapshot.read_text(), "{}")
        repo = self.root / "audit-repo"
        (repo / "apps/elyx").mkdir(parents=True)
        (repo / "apps/elyx/settings.json").symlink_to(self.root / "missing")
        result = subprocess.run(
            ["bash", str(ROOT / "scripts/audit-app-prefs.sh")],
            env=dict(os.environ, DOTFILES=str(repo)), capture_output=True, text=True,
            timeout=10
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Elyx preferences must be regular files", result.stdout)

    @unittest.skipUnless(sys.platform == "darwin", "Mac restore wrapper")
    def test_restore_wrapper_defers_host_and_omits_public_agent_settings(self):
        repo = self.root / "dotfiles"
        (repo / "scripts/lib").mkdir(parents=True)
        (repo / "apps/elyx").mkdir(parents=True)
        (repo / "apps.tsv").write_text("# no additional preference domains\n")
        shutil.copy2(ROOT / "scripts/validate-manifests.sh", repo / "scripts")
        shutil.copy2(ROOT / "scripts/lib/running-app-gate.sh", repo / "scripts/lib")
        (repo / "apps/elyx/settings.json").write_text('{"pixelGrid": true}')
        (repo / "apps/elyx/agent-settings.json").write_text(
            '{"newSessionConfig": {"model": {"provider": "anthropic", "modelId": "claude-example"}}}'
        )
        self.editor.write_text("{}")
        self.agent.write_text('{"preserve": true}')
        fakebin = self.root / "bin"
        fakebin.mkdir()
        osascript = fakebin / "osascript"
        osascript.write_text('#!/bin/sh\nprintf "false\\n"\n')
        osascript.chmod(0o755)

        def restore(term, public):
            return subprocess.run(
                ["bash", str(ROOT / "scripts/restore-apps.sh"), "--only", "elyx"],
                env=dict(os.environ, HOME=str(self.home), DOTFILES=str(repo),
                         TERM_PROGRAM=term, DOTFILES_PUBLIC_SNAPSHOT="1" if public else "0",
                         PATH=str(fakebin) + os.pathsep + os.environ["PATH"]),
                capture_output=True, text=True
            )

        result = restore("elyx", False)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("hosts this restore", result.stdout)
        self.assertEqual(json.loads(self.editor.read_text()), {})
        self.assertEqual(json.loads(self.agent.read_text()), {"preserve": True})
        result = restore("Terminal", True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(self.editor.read_text()), {"pixelGrid": True})
        self.assertEqual(json.loads(self.agent.read_text()), {"preserve": True})


if __name__ == "__main__":
    unittest.main()
