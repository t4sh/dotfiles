#!/usr/bin/env python3
"""Public read-only vault browsing regressions using disposable images."""

import os
import errno
import hashlib
import json
import plistlib
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


def run(*args, env):
    return subprocess.run(args, env=env, text=True, capture_output=True, check=False)


class PortableVaultRoutingTests(unittest.TestCase):
    def test_make_targets_keep_legacy_path_explicit(self) -> None:
        makefile = (ROOT / "Makefile").read_text()
        self.assertIn("scripts/secrets-backup.sh", makefile)
        self.assertIn("secrets-mount-legacy:", makefile)
        self.assertIn("scripts/secrets-mount.sh", makefile)

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.destination = self.root / "vault destination"
        self.destination.mkdir()
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.mount = "/Volumes/DotfilesSecrets 2"
        self.env = {**os.environ, "HOME": str(self.root),
                    "DOTFILES_LOCAL_DIR": str(self.root / "state"),
                    "PATH": f"{self.bin}:{os.environ['PATH']}"}
        self.env.pop("DOTFILES_BACKUP_DEST", None)
        self.attach = self.root / "attach.plist"
        self.attach.write_bytes(plistlib.dumps({"system-entities": [
            {"dev-entry": "/dev/disk91"},
            {"dev-entry": "/dev/disk92s1", "mount-point": self.mount}]}))
        self.volume = self.root / "volume.plist"
        self.volume.write_bytes(plistlib.dumps({"MountPoint": self.mount,
            "DeviceNode": "/dev/disk92s1", "WritableVolume": False, "WritableMedia": False}))
        for cmd, body in {
                "hdiutil": 'printf "%s\\n" "$@" > "$HOME/attached"; cat "$HOME/attach.plist"',
                "diskutil": 'cat "$HOME/volume.plist"',
                "open": 'printf "%s\\n" "$@" > "$HOME/opened"',
        }.items():
            script = self.bin / cmd
            script.write_text("#!/bin/sh\n" + body + "\n")
            script.chmod(0o755)

    def image(self, name):
        image = self.destination / name
        image.write_bytes(b"fixture image")
        digest = hashlib.sha256(image.read_bytes()).hexdigest()
        image.with_suffix(".json").write_text(json.dumps({
            "schema": 2, "filename": name, "sizeBytes": image.stat().st_size, "sha256": digest}))
        image.with_suffix(".sha256").write_text(f"{digest}  {name}\n")
        return image

    def browse(self):
        return run("make", "-C", str(ROOT), "secrets-mount", env=self.env)

    def assert_browsed(self, image):
        result = self.browse()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((self.root / "opened").read_text().splitlines(), ["-a", "Finder", self.mount])
        args = (self.root / "attached").read_text().splitlines()
        self.assertEqual(args[0], "attach")
        self.assertIn("-readonly", args)
        self.assertIn("-noautoopen", args)
        self.assertIn(str(image), args)

    def test_mount_skips_newer_incomplete_artifact(self):
        state = Path(self.env["DOTFILES_LOCAL_DIR"])
        state.mkdir()
        (state / "backup.destination").write_text(str(self.destination))
        complete = self.image("DotfilesSecrets-20260801-100000.dmg")
        (self.destination / "DotfilesSecrets-20260802-100000.dmg").touch()
        self.assert_browsed(complete)

    def test_verified_persistent_image_uses_reported_readonly_volume(self):
        self.env["DOTFILES_BACKUP_DEST"] = str(self.destination)
        self.image("DotfilesSecrets-20260801-100000.dmg")
        self.assert_browsed(self.image("DotfilesSecrets.dmg"))

    def test_bad_sidecars_stop_before_attach_or_open(self):
        self.env["DOTFILES_BACKUP_DEST"] = str(self.destination)
        for name in ("DotfilesSecrets-20260801-100000.dmg", "DotfilesSecrets.dmg"):
            with self.subTest(name=name):
                image = self.image(name)
                image.write_bytes(b"changed image")
                result = self.browse()
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("checksum" if "-" in name else "sidecars", result.stderr)
                self.assertFalse((self.root / "attached").exists())
                self.assertFalse((self.root / "opened").exists())

    def test_unconfirmed_mount_is_never_opened(self):
        self.env["DOTFILES_BACKUP_DEST"] = str(self.destination)
        self.image("DotfilesSecrets.dmg")
        info = plistlib.loads(self.volume.read_bytes())
        for change in ({"WritableVolume": True}, {"WritableMedia": True},
                       {"DeviceNode": "/dev/disk93s1"}, {"MountPoint": "/Volumes/Other"}):
            with self.subTest(change=change):
                self.volume.write_bytes(plistlib.dumps({**info, **change}))
                result = self.browse()
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse((self.root / "opened").exists())


@unittest.skipUnless(os.environ.get("DOTFILES_NATIVE_VAULT_TEST") == "1",
                     "opt-in native hdiutil fixture")
class NativeVaultBrowseTests(unittest.TestCase):
    def test_browsing_preserves_snapshot_mtime_and_closed_image_checksum(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            payload = root / "source"
            payload.mkdir()
            sample = payload / "sample.txt"
            sample.write_text("synthetic snapshot\n")
            os.utime(sample, (1600000000, 1600000000))
            image = root / "DotfilesSecrets.dmg"
            subprocess.run(["/usr/bin/hdiutil", "create", "-format", "UDRW", "-fs", "APFS",
                            "-encryption", "AES-256", "-stdinpass", "-srcfolder", str(payload),
                            "-volname", "Vault browse fixture", str(image)],
                           input=b"fixture-only", capture_output=True, check=True)
            verifier = ["python3", str(ROOT / "scripts/vault-integrity.py")]
            subprocess.run([*verifier, "sidecars", image], check=True)
            fakebin = root / "bin"
            fakebin.mkdir()
            # Supply the synthetic password without reading Keychain. Capture
            # Finder's argument so the same test runs on a Mac without a GUI.
            for cmd, body in {
                "hdiutil": 'printf %s fixture-only | /usr/bin/hdiutil "$@" -stdinpass',
                "open": 'test "$1" = -a && test "$2" = Finder && printf %s "$3" > "$HOME/opened"',
            }.items():
                tool = fakebin / cmd
                tool.write_text("#!/bin/sh\n" + body + "\n")
                tool.chmod(0o755)
            env = dict(os.environ, HOME=str(root), DOTFILES_BACKUP_DEST=str(root),
                       PATH=f"{fakebin}:{os.environ['PATH']}")
            try:
                result = run("make", "-C", str(ROOT), "secrets-mount", env=env)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                mounted = Path((root / "opened").read_text()) / sample.name
                self.assertTrue(os.statvfs(mounted).f_flag & os.ST_RDONLY)
                self.assertEqual(mounted.read_bytes(), sample.read_bytes())
                with self.assertRaises(OSError) as error:
                    os.utime(mounted, None)
                self.assertEqual(error.exception.errno, errno.EROFS)
                self.assertEqual(mounted.stat().st_mtime_ns, sample.stat().st_mtime_ns)
                reopened = run("make", "-C", str(ROOT), "secrets-mount", env=env)
                self.assertEqual(reopened.returncode, 0, reopened.stdout + reopened.stderr)
            finally:
                info = plistlib.loads(subprocess.check_output(["/usr/bin/hdiutil", "info", "-plist"]))
                for record in info["images"]:
                    if Path(record["image-path"]).resolve() == image:
                        device = record["system-entities"][0]["dev-entry"]
                        subprocess.run(["/usr/bin/hdiutil", "detach", device], check=True, capture_output=True)
            subprocess.run([*verifier, "check-image", image], check=True)



if __name__ == "__main__":
    unittest.main()
