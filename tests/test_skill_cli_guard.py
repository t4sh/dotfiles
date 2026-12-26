"""Reproduce global npx update against a live-shaped disposable skill lock."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


def tree_hash(content):
    blob = hashlib.sha1(b"blob " + str(len(content)).encode() + b"\0" + content).digest()
    tree = b"100644 SKILL.md\0" + blob
    return hashlib.sha1(b"tree " + str(len(tree)).encode() + b"\0" + tree).hexdigest()


@unittest.skipUnless(shutil.which("zsh"), "shell entrypoint fixture requires Zsh")
class SkillCliGuardTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name) / "home"
        self.repo = self.home / ".dotfiles"
        for relative in ("agents/skills", "config", "scripts", "bin"):
            (self.repo / relative).mkdir(parents=True)
        self.lock = self.repo / "agents/.skill-lock.json"
        self.original = b"held source bytes\n"
        names = ("held-one", "held-two", "ordinary")
        entries = {}
        for name in names:
            folder = self.repo / "agents/skills" / name
            folder.mkdir()
            (folder / "SKILL.md").write_bytes(self.original)
            entries[name] = {"sourceType": "github", "source": "fixture/repo",
                             "skillPath": f"{name}/SKILL.md", "commit": "a" * 40,
                             "skillFolderHash": tree_hash(self.original)}
        self.lock.write_text(json.dumps({"skills": entries}))
        self.holds = self.repo / "config/skills-refresh-holds.json"
        self.holds.write_text(json.dumps({name: {"reason": "fixture hold",
                                                 "commit": entries[name]["commit"],
                                                 "skillFolderHash": entries[name]["skillFolderHash"]}
                                          for name in names[:2]}))
        self.original_entries = entries
        self.fakebin = self.home / "bin"
        self.fakebin.mkdir()
        npx = self.fakebin / "npx"
        npx.write_text(f"#!{sys.executable}\n" + '''import json, os, sys
from pathlib import Path
root = Path(os.environ["HOME"]) / ".dotfiles"
lock = root / "agents/.skill-lock.json"
data = json.loads(lock.read_text())
args = sys.argv[1:]
with (root / "calls").open("a") as log:
    log.write(json.dumps(args) + "\\n")
if "prettier" in args:
    sys.exit(0)
if "update" in args or "upgrade" in args:
    if "--project" in args or "-p" in args:
        sys.exit(int(os.environ.get("PROJECT_EXIT", "0")))
    selected = [name for name in data["skills"] if name in args[2:]]
    if not selected:
        selected = list(data["skills"])
elif "add" in args or "install" in args:
    excluded = args[args.index("--exclude") + 1:] if "--exclude" in args else []
    selected = [name for name in data["skills"] if name not in excluded]
else:
    sys.exit(0)
for name in selected:
    (root / "agents/skills" / name / "SKILL.md").write_text("new source\\n")
    data["skills"][name]["commit"] = "b" * 40
    if name in ("shadcn", "vercel-composition-patterns", "hallmark"):
        sys.path.insert(0, str(root / "scripts"))
        from skill_holds import HALLMARK_ORIGINAL, git_tree_hash
        folder = root / "agents/skills" / name
        if name == "hallmark":
            (folder / "agents/openai.yaml").write_bytes(HALLMARK_ORIGINAL)
        data["skills"][name]["skillFolderHash"] = git_tree_hash(folder)
        if name == "vercel-composition-patterns":
            (folder / "metadata.json").unlink()
lock.write_text(json.dumps(data))
''')
        npx.chmod(0o755)
        for name in ("guard-skills.py", "skill_holds.py", "check-skill-installation.py", "skill_lock_names.py"):
            if (ROOT / "scripts" / name).exists():
                shutil.copy2(ROOT / "scripts" / name, self.repo / "scripts" / name)
        for name in ("npx-guard", "npx-stable"):
            if (ROOT / "bin" / name).exists():
                shutil.copy2(ROOT / "bin" / name, self.repo / "bin" / name)
        for name in ("npx-guard.sh",):
            source = ROOT / "scripts/lib" / name
            if source.exists():
                (self.repo / "scripts/lib").mkdir(exist_ok=True)
                shutil.copy2(source, self.repo / "scripts/lib" / name)
        self.env = dict(os.environ, HOME=str(self.home), FIXTURE_BIN=str(self.fakebin),
                        PYTHON_BIN=sys.executable, GH_HOST="github.com")
        localbin = self.home / ".local/bin"
        localbin.mkdir(parents=True)
        (localbin / "npx-stable-real").symlink_to(npx)
        (localbin / "npx-stable").symlink_to(self.repo / "bin/npx-stable")
        self.stable = localbin / "npx-stable"

    def shell(self, *args):
        return subprocess.run(
            ["zsh", "-f", "-c", 'source "$1"; shift; export PATH="$FIXTURE_BIN:$PATH"; npx "$@"',
             "fixture", str(ROOT / "zsh/zshenv"), *args],
            cwd=self.home, env=self.env, text=True, capture_output=True, timeout=20
        )

    def assert_holds(self):
        after = json.loads(self.lock.read_text())["skills"]
        for name in ("held-one", "held-two"):
            self.assertEqual((self.repo / "agents/skills" / name / "SKILL.md").read_bytes(),
                             self.original, name)
            self.assertEqual(after[name], self.original_entries[name], name)

    def calls(self):
        log = self.repo / "calls"
        return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    def add_shadcn(self):
        folder = self.repo / "agents/skills/shadcn"
        folder.mkdir()
        (folder / "SKILL.md").write_bytes(self.original)
        entries = json.loads(self.lock.read_bytes())
        entries["skills"]["shadcn"] = {
            "sourceType": "github", "source": "shadcn-ui/ui", "skillPath": "skills/shadcn/SKILL.md",
            "commit": "a" * 40, "skillFolderHash": tree_hash(self.original),
        }
        self.lock.write_text(json.dumps(entries))
        resources = self.repo / "config/skill-install-resources.json"
        row = {"source": "shadcn-ui/ui", "sourcePath": "skills/shadcn/SKILL.md",
               "path": "agents/skills/shadcn/SKILL.md", "commit": "a" * 40,
               "sha256": hashlib.sha256(self.original).hexdigest()}
        resources.write_text(json.dumps({"resources": [row], "version": 1}))
        return resources, row

    def test_hallmark_guard_checks_source_and_reapplies_correction(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        from skill_holds import HALLMARK_CORRECTED, HALLMARK_ORIGINAL, git_tree_hash
        folder = self.repo / "agents/skills/hallmark"
        metadata = folder / "agents/openai.yaml"
        metadata.parent.mkdir(parents=True)
        (folder / "SKILL.md").write_bytes(self.original)
        metadata.write_bytes(HALLMARK_ORIGINAL)
        lock = json.loads(self.lock.read_bytes())
        lock["skills"]["hallmark"] = {
            "sourceType": "github", "source": "Nutlope/hallmark",
            "skillPath": "skills/hallmark/SKILL.md", "commit": "a" * 40,
            "skillFolderHash": git_tree_hash(folder),
        }
        self.lock.write_text(json.dumps(lock))
        metadata.write_bytes(HALLMARK_CORRECTED)
        result = self.shell("skills", "add", "other/repo", "-g", "--all")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("hallmark", self.calls()[-1])
        self.assertEqual((folder / "SKILL.md").read_bytes(), self.original)
        calls = self.calls()
        result = self.shell("skills", "add", "other/repo", "-g", "--rename", "hallmark")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.calls(), calls)
        for args in (("add", "Nutlope/hallmark", "-g", "--skill", "hallmark"),
                     ("update", "-g", "hallmark")):
            result = self.shell("skills", *args)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(metadata.read_bytes(), HALLMARK_CORRECTED)
            self.assertEqual(json.loads(self.lock.read_bytes())["skills"]["hallmark"]["commit"], "b" * 40)
            self.assert_holds()
        metadata.write_bytes(b"local edit")
        calls = self.calls()
        result = self.shell("skills", "update", "-g", "hallmark")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.calls(), calls)
        self.assertEqual(metadata.read_bytes(), b"local edit")

    def test_vercel_guard_restores_metadata_before_project_update(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        from skill_holds import VERCEL, git_tree_hash
        folder = self.repo / "agents/skills" / VERCEL
        folder.mkdir()
        (folder / "SKILL.md").write_bytes(self.original)
        metadata = folder / "metadata.json"
        original = b'{"version":1}\n'
        metadata.write_bytes(original)
        lock = json.loads(self.lock.read_bytes())
        lock["skills"][VERCEL] = {
            "sourceType": "github", "source": "vercel-labs/agent-skills",
            "skillPath": "skills/composition-patterns/SKILL.md", "commit": "a" * 40,
            "skillFolderHash": git_tree_hash(folder),
        }
        self.lock.write_text(json.dumps(lock))
        resources = self.repo / "config/skill-install-resources.json"
        rows = [{"source": "vercel-labs/agent-skills", "sourcePath": "skills/composition-patterns/" + f.name,
                 "path": f.relative_to(self.repo).as_posix(), "commit": "a" * 40,
                 "sha256": hashlib.sha256(f.read_bytes()).hexdigest()} for f in folder.iterdir()]
        resources.write_text(json.dumps({"version": 1, "resources": rows}))
        for foreign in ("other/repo", "vercel-labs/agent-skills-fork"):
            result = self.shell("skills", "add", foreign, "-g", "--all")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(VERCEL, self.calls()[-1])
            self.assertEqual((folder / "SKILL.md").read_bytes(), self.original)
        calls = self.calls()
        result = self.shell("skills", "add", "other/repo", "-g", "--rename", VERCEL)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.calls(), calls)
        self.env["PROJECT_EXIT"] = "17"
        result = self.shell("skills", "update", "-g", "-p", VERCEL)
        self.assertEqual(result.returncode, 17, result.stderr)
        self.assertEqual(metadata.read_bytes(), original)
        self.assertEqual({r["commit"] for r in json.loads(resources.read_bytes())["resources"]}, {"b" * 40})
        result = self.shell("skills", "add", "vercel-labs/agent-skills", "-g", "--skill", VERCEL)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls()[-1].count(VERCEL), 1)
        self.assertEqual(metadata.read_bytes(), original)
        self.assert_holds()

    def test_global_add_reserves_shadcn_for_the_approved_source(self):
        resources, row = self.add_shadcn()
        original = json.loads(self.lock.read_bytes())["skills"]["shadcn"]
        for args in (("add", "other/repo", "-g", "--skill", "*"),
                     ("install", "-g", "shadcn-ui/ui-fork", "--all"),
                     ("install", "-gq", "other/repo", "--skill", "*"),
                     ("add", "other/repo", "-g", "--skill", "*", "--", "--list"),
                     ("add", "--skill", "shadcn-ui/ui", "-g", "other/repo"),
                     ("add", "./shadcn-ui/ui", "--global", "--skill", "shadcn")):
            with self.subTest(args=args):
                result = self.shell("skills", *args)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual((self.repo / row["path"]).read_bytes(), self.original)
                self.assertEqual(json.loads(self.lock.read_bytes())["skills"]["shadcn"], original)
                self.assertEqual(json.loads(resources.read_bytes())["resources"], [row])
                self.assert_holds()
        self.assertEqual(json.loads(self.lock.read_bytes())["skills"]["ordinary"]["commit"], "b" * 40)
        calls = self.calls()
        for rename in (("--rename", "SHADCN"), ("--rename=shadcn",)):
            result = self.shell("skills", "add", "shadcn-ui/ui", "-g", "--skill", "other", *rename)
            self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.calls(), calls)
        self.env["GH_HOST"] = "github.example.org"
        result = self.shell("skills", "add", "-g", "shadcn-ui/ui", "--all")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.repo / row["path"]).read_bytes(), self.original)
        self.env["GH_HOST"] = "github.com"
        result = self.shell("skills", "add", "-g", "shadcn-ui/ui", "--skill", "shadcn")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(resources.read_bytes())["resources"][0]["commit"], "b" * 40)
        result = self.shell("skills", "install", "--skill", "shadcn", "-g", "https://github.com/shadcn-ui/ui.git")
        self.assertEqual(result.returncode, 0, result.stderr)
        call = self.calls()[-1]
        self.assertNotIn("shadcn", call[call.index("--exclude") + 1:])
        self.assert_holds()

    def test_global_update_rejects_foreign_shadcn_lock_before_installer(self):
        self.add_shadcn()
        data = json.loads(self.lock.read_bytes())
        data["skills"]["shadcn"]["source"] = "other/repo"
        self.lock.write_text(json.dumps(data))
        result = self.shell("skills", "update", "-g", "shadcn")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.calls(), [])
        self.assert_holds()

    def test_shadcn_global_success_survives_failed_project_update(self):
        resources, row = self.add_shadcn()
        project = self.home / ".agents/skills/example"
        project.mkdir(parents=True)
        (project / "SKILL.md").write_bytes(b"project")
        self.env["PROJECT_EXIT"] = "17"
        result = self.shell("skills", "update", "shadcn")
        self.assertEqual(result.returncode, 17, result.stderr)
        self.assertEqual(self.calls(), [["skills", "update", "--global", "shadcn"],
                                        ["skills", "update", "--project", "shadcn"]])
        row.update(commit="b" * 40, sha256=hashlib.sha256(b"new source\n").hexdigest())
        self.assertEqual(json.loads(resources.read_bytes())["resources"], [row])
        result = self.shell("skills", "update", "-g", "ordinary")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_holds()

    def test_direct_global_refresh_updates_shadcn_checksums(self):
        resources, row = self.add_shadcn()
        result = self.shell("skills@latest", "update", "-g", "shadcn")
        self.assertEqual(result.returncode, 0, result.stderr)
        row.update(commit="b" * 40, sha256=hashlib.sha256(b"new source\n").hexdigest())
        self.assertEqual(json.loads(resources.read_bytes())["resources"], [row])
        self.assert_holds()

    def test_plain_global_update_preserves_every_hold(self):
        result = self.shell("skills@latest", "update", "-g")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_holds()
        after = json.loads(self.lock.read_text())["skills"]
        self.assertEqual(after["ordinary"]["commit"], "b" * 40)
        self.assertEqual(self.calls(), [["skills@latest", "update", "--global", "ordinary"]])

    def test_global_update_skips_repo_owned_local_skill(self):
        name = "code-review-nextjs"
        folder = self.repo / "agents/skills" / name
        folder.mkdir()
        (folder / "SKILL.md").write_bytes(self.original)
        entry = {"source": "local", "sourceType": "local", "skillPath": f"{name}/SKILL.md",
                 "installedAt": "2026-04-13T03:15:00.000Z", "updatedAt": "2026-04-13T03:15:00.000Z"}
        lock = json.loads(self.lock.read_text())
        lock["skills"][name] = entry
        self.lock.write_text(json.dumps(lock))

        for args in ((), (name.upper(),), (name, "ordinary")):
            with self.subTest(args=args):
                result = self.shell("skills@latest", "update", "-g", *args)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual((folder / "SKILL.md").read_bytes(), self.original)
                self.assertEqual(json.loads(self.lock.read_text())["skills"][name], entry)
                self.assertIn("LOCAL:", result.stdout)
                self.assert_holds()

        self.assertEqual(self.calls(), [["skills@latest", "update", "--global", "ordinary"]] * 2)

    def test_stable_alias_update_keeps_discover_and_source_filters(self):
        result = subprocess.run(
            [str(self.stable), "--yes", "skills@latest", "upgrade", "--global",
             "--discover", "--source", "fixture/repo"], cwd=self.home,
            env=self.env, capture_output=True, text=True, timeout=20
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_holds()
        self.assertEqual(self.calls(), [
            ["--yes", "skills@latest", "upgrade", "--global", "--discover", "--source",
             "fixture/repo", "ordinary"]])

    def test_npx_package_call_cannot_bypass_hold_guard(self):
        for args in (
            ("--yes", "--package", "skills", "-c", "skills update -g"),
            ("--package=skills@latest", "--call=skills update -g"),
            ("-p=skills@latest", "-c", "skills update -g"),
            ("-padd-skill", "--call", "add-skill update -g"),
        ):
            with self.subTest(args=args):
                result = self.shell(*args)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("npx shell calls cannot enforce holds", result.stderr)
                self.assertEqual(self.calls(), [])
                self.assert_holds()
        result = self.shell("--package=skills@latest", "skills", "update", "-g", "ordinary")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls(), [
            ["--package=skills@latest", "skills", "update", "--global", "ordinary"]])
        self.assert_holds()

    def test_global_update_rejects_missing_source_value(self):
        for args in (("--source",), ("--source", "--discover")):
            result = self.shell("skills", "update", "-g", *args)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("--source requires a skill source", result.stderr)
            self.assertEqual(self.calls(), [])
            self.assert_holds()

    def test_named_hold_never_reaches_installer_and_all_held_is_noop(self):
        result = self.shell("skills", "update", "-g", "HELD-ONE", "held-two")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls(), [])
        self.assert_holds()
        holds = json.loads(self.holds.read_text())
        entry = self.original_entries["ordinary"]
        holds["ordinary"] = {"reason": "also held", "commit": entry["commit"],
                             "skillFolderHash": entry["skillFolderHash"]}
        self.holds.write_text(json.dumps(holds))
        result = self.shell("skills@latest", "update", "-g")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls(), [])
        self.assert_holds()

    def test_global_add_excludes_all_holds_and_rejects_rename(self):
        result = self.shell("skills", "add", "fixture/repo", "-g", "--skill", "*")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_holds()
        self.assertEqual(self.calls()[0][-3:], ["--exclude", "held-one", "held-two"])
        result = self.shell("skills", "add", "fixture/repo", "-g", "--rename", "HELD-ONE")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(len(self.calls()), 1)
        result = self.shell("skills", "install", "-g", "fixture/repo", "--skill", "*")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls()[-1][-3:], ["--exclude", "held-one", "held-two"])
        self.assert_holds()

    def test_unscoped_home_update_and_explicit_project_passthrough(self):
        (self.home / ".agents").symlink_to(self.repo / "agents", target_is_directory=True)
        result = self.shell("skills", "update")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_holds()
        self.assertEqual(self.calls()[0], ["skills", "update", "--global", "ordinary"])
        result = self.shell("skills", "update", "-p")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(len(self.calls()), 1)
        (self.home / ".agents").unlink()
        result = self.shell("skills", "update", "-p", "held-one")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls()[-1], ["skills", "update", "-p", "held-one"])

    def test_drifted_hold_fails_before_any_global_installer(self):
        (self.repo / "agents/skills/held-one/SKILL.md").write_text("drift")
        result = self.shell("skills", "update", "-g")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("source bytes", result.stderr)
        self.assertEqual(self.calls(), [])
        (self.repo / "agents/skills/held-one/SKILL.md").write_bytes(self.original)
        data = json.loads(self.lock.read_text())
        data["skills"]["held-two"]["commit"] = "f" * 40
        self.lock.write_text(json.dumps(data))
        result = self.shell("skills", "update", "-g")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("approved pin", result.stderr)
        self.assertEqual(self.calls(), [])

    def test_unrelated_npx_passes_arguments_unchanged(self):
        result = self.shell("--yes", "prettier", "skills", "update")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls(), [["--yes", "prettier", "skills", "update"]])
        self.assert_holds()


if __name__ == "__main__":
    unittest.main()
