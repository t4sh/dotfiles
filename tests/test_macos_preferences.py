"""Public macOS preference boundary: policy is portable, personal capture is private."""
import importlib.util
import json
from unittest.mock import patch, call
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class PublicMacPreferences(unittest.TestCase):
    def test_personal_capture_refused_before_reading_preferences(self):
        with tempfile.TemporaryDirectory() as temporary:
            snapshot = Path(temporary) / "personal.json"
            env = {**os.environ, "DOTFILES_MACOS_PREFERENCES": str(snapshot)}
            env.pop("DOTFILES_PUBLIC_SNAPSHOT", None)
            result = subprocess.run([sys.executable, str(ROOT / "scripts/macos-preferences.py"), "capture"],
                                    env=env, text=True, capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("invalid choice", result.stderr)
            self.assertFalse(snapshot.exists())

    def test_personal_snapshot_is_gitignored(self):
        result = subprocess.run(["git", "check-ignore", "-q", "config/macos-preferences.json"], cwd=ROOT)
        self.assertEqual(result.returncode, 0)

    def test_missing_and_unreadable_keys_are_distinct(self):
        module = self.helper()
        missing = subprocess.CalledProcessError(1, "defaults", stderr="The domain/default pair of (domain, key) does not exist")
        denied = subprocess.CalledProcessError(1, "defaults", stderr="Permission denied")
        with patch.object(module.subprocess, "check_output", side_effect=[missing, "0", "2.5", denied]):
            self.assertIsNone(module.read_setting("domain", "key"))
            self.assertEqual(module.read_number("domain", "key", "bool"), 0)
            self.assertEqual(module.read_number("domain", "key", "number"), 2.5)
            with self.assertRaisesRegex(ValueError, "Could not read"):
                module.read_setting("domain", "key")

    def test_appearance_and_unset_screenshot_restore(self):
        module = self.helper()
        with tempfile.TemporaryDirectory() as tmp:
            snapshot = Path(tmp) / "policy.json"
            for mode, switch, style in (("auto", 1, None), ("light", 0, None), ("dark", None, "Dark")):
                values = dict.fromkeys(module.schema())
                values[module.SWITCH] = switch
                snapshot.write_text(json.dumps(dict(version=2, values=values, appearance=mode, screenshot_location=None)))
                with self.subTest(mode=mode), patch.dict(os.environ, {"DOTFILES_MACOS_PREFERENCES": str(snapshot)}), \
                        patch.object(sys, "argv", ["policy", "apply"]), patch.object(sys, "platform", "darwin"), \
                        patch.object(module, "run", return_value="27.0"), patch.object(module, "write_setting") as write:
                    os.environ.pop("DOTFILES_CAPTURE_DIR", None)
                    module.main()
                    self.assertIn(call(module.SCREEN, "location", "string", None), write.call_args_list)
                    styles = [c for c in write.call_args_list if c.args[1] == module.STYLE]
                    self.assertEqual(styles, [] if mode == "auto" else [call("NSGlobalDomain", module.STYLE, "string", style)])

    def test_brightness_runtime_key_does_not_hide_policy(self):
        spec = importlib.util.spec_from_file_location("drift", ROOT / "scripts/lib/plist_drift.py")
        drift = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(drift)
        settings = {"lastCombinedBrightnessValue@AppleController@Display:2": 0.5, "brightnessPolicy": 1}
        self.assertEqual(drift.strip_volatile(settings), {"brightnessPolicy": 1})

    def helper(self):
        spec = importlib.util.spec_from_file_location("mac_preferences", ROOT / "scripts/macos-preferences.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_keyboard_policy_and_major_mapping(self):
        module = self.helper()
        policy = (ROOT / "config/macos-preferences.tsv").read_text()
        for key in ("KeyRepeat", "InitialKeyRepeat", "AppleKeyboardUIMode"):
            self.assertIn(key, policy)
        self.assertIn("AppleFnUsageType", (ROOT / "macos/KEYBOARD.md").read_text())
        self.assertEqual(module.actual_key("@FocusModes", 26), "NSStatusItem VisibleCC FocusModes")
        self.assertEqual(module.actual_key("@FocusModes", 27), "NSStatusItem VisibleCC FocusModes")
        self.assertEqual(module.actual_key("@FocusModes", 15), "NSStatusItem Visible FocusModes")


if __name__ == "__main__":
    unittest.main()
