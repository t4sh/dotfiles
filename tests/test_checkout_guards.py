"""Exercise checkout guards in disposable repositories and home directories."""

import os
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class CheckoutGuardTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="dotfiles-checkout-")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.repo = self.base / "checkout with spaces"
        self.home = self.base / "home"
        self.repo.mkdir()
        self.home.mkdir()
        self.env = {
            key: value for key, value in os.environ.items()
            if not key.startswith("GIT_")
        }
        self.env.update(
            HOME=str(self.home), DOTFILES=str(self.repo),
            GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
        )

    def run_command(self, *args):
        return subprocess.run(
            args, cwd=self.repo, env=self.env, text=True, encoding="utf-8",
            errors="replace", capture_output=True,
        )

    def run_ok(self, *args):
        result = self.run_command(*args)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def write(self, relative, content):
        path = self.repo / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8", newline="\n")
        return path

    def copy(self, relative):
        target = self.repo / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / relative, target)

    def prepare_hook(self):
        if os.name != "nt":
            fakebin = self.base / "bin"
            fakebin.mkdir()
            gitleaks = fakebin / "gitleaks"
            gitleaks.write_bytes(b"#!/bin/sh\nexit 0\n")
            gitleaks.chmod(0o755)
            self.env["PATH"] = f"{fakebin}{os.pathsep}{self.env['PATH']}"
        else:
            # Native Git Bash runs the installed scanner and resolves managed
            # Python through the production hook, as on an ordinary checkout.
            self.assertIsNotNone(shutil.which("gitleaks"), "native fixture requires Gitleaks")
        self.env["PYTHON_BIN"] = sys.executable
        self.run_ok("git", "init", "-q")
        self.copy(".githooks/pre-commit")
        self.copy("scripts/lib/hook-python.sh")
        self.run_ok("git", "config", "core.hooksPath", ".githooks")
        self.run_ok("git", "config", "core.autocrlf", "false")

    def test_skillsfile_check_uses_the_index_in_both_directions(self):
        self.prepare_hook()
        # Git can supply a separate index for partial commits. Leave the
        # checkout's normal index empty so falling back to it cannot pass.
        self.env["GIT_INDEX_FILE"] = str(self.base / "commit index")
        self.copy("scripts/gen-skillsfile.py")
        self.copy("scripts/skill_lock_names.py")
        self.copy("scripts/skill_holds.py")
        self.copy("scripts/check-skill-installation.py")
        self.write("agents/.skill-lock.json", '{"skills": {}}\n')
        self.write("config/skills-refresh-holds.json", "{}\n")
        self.run_ok(sys.executable, "scripts/gen-skillsfile.py")
        skillsfile = self.repo / "Skillsfile"
        valid = skillsfile.read_bytes()
        invalid = valid + b"# stale generated content\n"

        skillsfile.write_bytes(invalid)
        self.run_ok("git", "add", ".")
        skillsfile.write_bytes(valid)
        result = self.run_command("git", "hook", "run", "pre-commit")
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Skillsfile out of sync", result.stderr)
        self.assertEqual(skillsfile.read_bytes(), valid)
        self.assertEqual(
            self.run_ok("git", "show", ":Skillsfile").stdout.encode(), invalid,
        )

        self.run_ok("git", "add", "Skillsfile")
        skillsfile.write_bytes(invalid)
        self.run_ok("git", "hook", "run", "pre-commit")
        self.assertEqual(skillsfile.read_bytes(), invalid)
        self.assertEqual(
            self.run_ok("git", "show", ":Skillsfile").stdout.encode(), valid,
        )

    def test_rulebook_check_uses_the_staged_rules_and_checker(self):
        self.prepare_hook()
        audit = self.write(
            "scripts/audit-rules.sh",
            '#!/bin/bash\ngrep -Fxq valid "$DOTFILES/agents/AGENTS.md"\n',
        )
        audit.chmod(0o755)
        rules = self.write("agents/AGENTS.md", "invalid\n")
        self.run_ok("git", "add", ".")
        rules.write_text("valid\n")
        result = self.run_command("git", "hook", "run", "pre-commit")
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("rulebook ownership contract drifted", result.stderr)

        self.run_ok("git", "add", "agents/AGENTS.md")
        audit.write_text("#!/bin/bash\nexit 42\n")
        self.run_ok("git", "hook", "run", "pre-commit")

    def test_shadcn_resource_only_change_checks_staged_pins(self):
        self.prepare_hook()
        for name in ("gen-skillsfile.py", "skill_lock_names.py", "skill_holds.py", "check-skill-installation.py"):
            self.copy("scripts/" + name)
        self.write("scripts/audit-rules.sh", "#!/bin/bash\nexit 0\n").chmod(0o755)
        self.write("config/skills-refresh-holds.json", "{}\n")
        self.write("agents/skills/shadcn/SKILL.md", "original\n")
        self.run_ok("git", "add", "agents/skills/shadcn")
        tree = self.run_ok("git", "write-tree").stdout.strip()
        pinned = self.run_ok("git", "rev-parse", tree + ":agents/skills/shadcn").stdout.strip()
        entry = {"source": "shadcn-ui/ui", "sourceType": "github", "skillPath": "skills/shadcn/SKILL.md",
                 "commit": "a" * 40, "skillFolderHash": pinned}
        self.write("agents/.skill-lock.json", json.dumps({"skills": {"shadcn": entry}}))
        record = {"source": entry["source"], "sourcePath": entry["skillPath"], "commit": entry["commit"],
                  "path": "agents/skills/shadcn/SKILL.md", "sha256": "0" * 64}
        manifest = self.write("config/skill-install-resources.json",
                              json.dumps({"version": 1, "resources": [record]}))
        self.run_ok(sys.executable, "scripts/gen-skillsfile.py")
        self.run_ok("git", "add", ".")
        self.run_ok("git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                    "-c", "commit.gpgsign=false", "commit", "-m", "Seed shadcn resources")
        valid = manifest.read_bytes()
        manifest.write_bytes(valid.replace(b"a" * 40, b"b" * 40))
        self.run_ok("git", "add", "config/skill-install-resources.json")
        manifest.write_bytes(valid)
        result = self.run_command("git", "hook", "run", "pre-commit")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("shadcn: stale resource pins", result.stderr)

    def test_held_reference_change_is_rejected_from_the_staged_tree(self):
        self.prepare_hook()
        for name in ("gen-skillsfile.py", "skill_lock_names.py", "skill_holds.py", "check-skill-installation.py"):
            self.copy("scripts/" + name)
        audit = self.write("scripts/audit-rules.sh", "#!/bin/bash\nexit 0\n")
        audit.chmod(0o755)
        self.write("agents/skills/held/SKILL.md", "pinned skill\n")
        reference = self.write("agents/skills/held/reference.md", "pinned reference\n")
        self.run_ok("git", "add", "agents/skills/held")
        tree = self.run_ok("git", "write-tree").stdout.strip()
        pinned = self.run_ok("git", "rev-parse", tree + ":agents/skills/held").stdout.strip()
        lock_entry = {"sourceType": "github", "source": "fixture/repo", "skillPath": "held/SKILL.md",
                      "commit": "a" * 40, "skillFolderHash": pinned}
        self.write("agents/.skill-lock.json", json.dumps({"skills": {"held": lock_entry}}))
        self.write("config/skills-refresh-holds.json", json.dumps({"held": {
            "reason": "fixture hold", "commit": lock_entry["commit"], "skillFolderHash": pinned
        }}))
        self.run_ok(sys.executable, "scripts/gen-skillsfile.py")
        self.run_ok("git", "add", ".")
        self.run_ok("git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                    "-c", "commit.gpgsign=false", "commit", "-m", "Seed pinned source")
        reference.write_text("changed reference\n")
        self.run_ok("git", "add", "agents/skills/held/reference.md")
        reference.write_text("pinned reference\n")
        result = self.run_command("git", "hook", "run", "pre-commit")
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("source bytes or modes differ from the approved pin", result.stderr)

    def test_unheld_locked_tree_must_be_complete_in_the_index(self):
        self.prepare_hook()
        for name in ("gen-skillsfile.py", "skill_lock_names.py", "skill_holds.py", "check-skill-installation.py"):
            self.copy("scripts/" + name)
        audit = self.write("scripts/audit-rules.sh", "#!/bin/bash\nexit 0\n")
        audit.chmod(0o755)
        self.write("agents/skills/example/SKILL.md", "example\n")
        reference = self.write("agents/skills/example/reference.md", "pinned reference\n")
        self.run_ok("git", "add", "agents/skills/example")
        tree = self.run_ok("git", "write-tree").stdout.strip()
        pinned = self.run_ok("git", "rev-parse", tree + ":agents/skills/example").stdout.strip()
        lock = {"skills": {"example": {"sourceType": "github", "source": "fixture/repo",
            "skillPath": "example/SKILL.md", "commit": "a" * 40, "skillFolderHash": pinned}}}
        self.write("agents/.skill-lock.json", json.dumps(lock))
        self.write("config/skills-refresh-holds.json", "{}\n")
        self.run_ok(sys.executable, "scripts/gen-skillsfile.py")
        self.run_ok("git", "add", ".")
        self.run_ok("git", "update-index", "--force-remove", "agents/skills/example/reference.md")
        result = self.run_command("git", "hook", "run", "pre-commit")
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("staged skill snapshot integrity check failed", result.stderr)
        self.assertIn("example: source tree differs", result.stderr)
        self.run_ok("git", "add", "agents/skills/example/reference.md")
        reference.unlink()
        self.run_ok("git", "hook", "run", "pre-commit")

    @unittest.skipUnless(shutil.which("zsh"), "dot-backup is a Zsh function")
    def test_dotbackup_commits_held_skill_refresh_with_policy_and_verifier(self):
        self.prepare_hook()
        self.env["PYTHONDONTWRITEBYTECODE"] = "1"
        for name in ("gen-skillsfile.py", "skill_lock_names.py", "skill_holds.py", "check-skill-installation.py"):
            self.copy("scripts/" + name)
        audit = self.write("scripts/audit-rules.sh", "#!/bin/bash\nexit 0\n")
        audit.chmod(0o755)
        for path in ("Brewfile", "apps/fixture", "services/fixture", "config/codex/config.toml",
                     "macos/dock-backup.plist", "macos/dock-layout.plist", "unrelated.txt"):
            self.write(path, "initial\n")
        self.write("apps.tsv", "")
        self.write("config/skill-install-resources.json", '{"resources": []}\n')
        self.write("agents/SKILL-INSTALLATION.md", "initial guidance\n")
        self.write("tests/test_skill_refresh_holds.py", "# initial tests\n")
        retired_test = self.write("tests/test_skill_installation.py", "# retired fixture\n")
        reference = self.write("agents/skills/held/reference.md", "pinned reference\n")
        self.write("agents/skills/held/SKILL.md", "pinned skill\n")

        def skill_tree():
            self.run_ok("git", "add", "agents/skills/held")
            tree = self.run_ok("git", "write-tree").stdout.strip()
            return self.run_ok("git", "rev-parse", tree + ":agents/skills/held").stdout.strip()

        locked = {"sourceType": "github", "source": "fixture/repo", "skillPath": "held/SKILL.md",
                  "commit": "a" * 40, "skillFolderHash": skill_tree()}
        self.write("agents/.skill-lock.json", json.dumps({"skills": {"held": locked}}))
        hold = {"reason": "fixture hold", "commit": locked["commit"],
                "skillFolderHash": locked["skillFolderHash"]}
        self.write("config/skills-refresh-holds.json", json.dumps({"held": hold}))
        self.run_ok(sys.executable, "scripts/gen-skillsfile.py")
        self.run_ok("git", "add", ".")
        self.run_ok("git", "config", "user.name", "Fixture")
        self.run_ok("git", "config", "user.email", "fixture@example.invalid")
        self.run_ok("git", "commit", "-qm", "Seed held source")

        reference.write_text("new upstream reference\n")
        locked.update(commit="b" * 40, skillFolderHash=skill_tree())
        reference.write_text("new upstream reference with local correction\n")
        hold.update(reason="refreshed hold", commit=locked["commit"],
                    skillFolderHash=locked["skillFolderHash"], patchedFolderHash=skill_tree())
        self.write("agents/.skill-lock.json", json.dumps({"skills": {"held": locked}}))
        self.write("config/skills-refresh-holds.json", json.dumps({"held": hold}))
        self.write("config/skill-install-resources.json", '{"resources": [], "version": 2}\n')
        verifier = self.repo / "scripts/skill_holds.py"
        verifier.write_text(verifier.read_text() + "\n# Reviewed verifier update.\n")
        self.write("agents/SKILL-INSTALLATION.md", "refreshed guidance\n")
        self.write("tests/test_skill_refresh_holds.py", "# refreshed tests\n")
        retired_test.unlink()
        self.run_ok("git", "add", "-A", "--", "tests/test_skill_installation.py")
        self.run_ok(sys.executable, "scripts/gen-skillsfile.py")
        self.write("unrelated.txt", "unrelated staged change\n")
        self.run_ok("git", "add", "unrelated.txt")

        (self.home / ".dotfiles").symlink_to(self.repo, target_is_directory=True)
        script = (
            'source "$1"\n'
            'bash() { return 0 }\n'
            'make() { return 0 }\n'
            'python3() { "$PYTHON_BIN" "$@" }\n'
            "read() { reply=''; return 0 }\n"
            "vared() { msg=''; return 0 }\n"
            'dot-backup\n'
        )
        alias = str(ROOT / "zsh/lib/42-aliases-git.zsh")
        result = self.run_ok("zsh", "-f", "-c", script, "fixture", alias)
        self.assertIn("Skillsfile is in sync", result.stdout + result.stderr)
        committed = self.run_ok("git", "show", "--pretty=", "--name-only", "HEAD").stdout.splitlines()
        self.assertEqual(set(committed), {
            "Skillsfile", "agents/.skill-lock.json", "agents/skills/held/reference.md",
            "config/skills-refresh-holds.json", "config/skill-install-resources.json",
            "scripts/skill_holds.py", "agents/SKILL-INSTALLATION.md", "tests/test_skill_refresh_holds.py",
            "tests/test_skill_installation.py",
        })
        self.assertEqual(self.run_ok("git", "diff", "--cached", "--name-only").stdout.splitlines(),
                         ["unrelated.txt"])

        # A subsequent routine backup must still leave independent code work
        # outside the managed backup pathspec.
        verifier.write_text(verifier.read_text() + "\n# Unrelated verifier work.\n")
        self.write("Brewfile", "routine backup\n")
        self.run_ok("zsh", "-f", "-c", script, "fixture", alias)
        committed = self.run_ok("git", "show", "--pretty=", "--name-only", "HEAD").stdout.splitlines()
        self.assertEqual(committed, ["Brewfile"])
        self.assertEqual(self.run_ok("git", "diff", "--cached", "--name-only").stdout.splitlines(),
                         ["unrelated.txt"])
        self.assertEqual(self.run_ok("git", "diff", "--name-only").stdout.splitlines(),
                         ["scripts/skill_holds.py"])

    def test_link_check_and_unlink_process_an_unterminated_final_row(self):
        for relative in ("scripts/link.sh", "scripts/unlink.sh", "scripts/validate-manifests.sh"):
            self.copy(relative)
        source = self.write("payload", "fixture\n")
        self.write("symlinks.tsv", "$DOTFILES/payload\t$HOME/.fixture")
        result = self.run_command("/bin/bash", "scripts/link.sh", "--check")
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("1 drifted destination(s)", result.stdout)

        link = self.home / ".fixture"
        link.symlink_to(source)
        self.run_ok("/bin/bash", "scripts/link.sh", "--check")
        self.run_ok("/bin/bash", "scripts/unlink.sh")
        self.assertFalse(link.is_symlink())
        self.assertTrue(source.is_file())

    def test_checkout_validation_rejects_absent_repo_sources(self):
        self.copy("scripts/validate-manifests.sh")
        self.write(
            "symlinks.tsv",
            "$DOTFILES/payload\t$HOME/.fixture\n"
            "$HOME/.secrets/fixture\t$HOME/.vault-backed\n",
        )
        self.write("apps.tsv", "com.example.fixture\tFixture\tapps/fixture.plist\n")
        validator = ("/bin/bash", "scripts/validate-manifests.sh", "all")
        self.run_ok(*validator)
        result = self.run_command(*validator, "--check-sources")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("missing repository source: $DOTFILES/payload", result.stderr)

        self.write("payload", "fixture\n")
        result = self.run_command(*validator, "--check-sources")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("missing app snapshot: apps/fixture.plist", result.stderr)

        self.write("apps/fixture.plist", "<plist><dict/></plist>\n")
        self.run_ok(*validator, "--check-sources")


if __name__ == "__main__":
    unittest.main()
