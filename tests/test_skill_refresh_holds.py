"""Exercise the generated refresh with dummy installers, never live skills."""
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
sys.path.insert(0, str(ROOT / "scripts"))
from unittest.mock import patch
from skill_holds import VERCEL, cli_folder_hash, git_tree_hash, sync_resources
BASH = (str(Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Git/bin/bash.exe")
        if os.name == "nt" else shutil.which("bash"))


class SkillRefreshHoldsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="skill holds ")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        for folder in ("scripts", "config", "agents/skills"):
            (self.root / folder).mkdir(parents=True)
        for name in ("gen-skillsfile.py", "skill_lock_names.py", "normalize-skill-lock.py", "skill_holds.py"):
            shutil.copy2(ROOT / "scripts" / name, self.root / "scripts" / name)
        skills = {name: {"sourceType": "github", "source": source, "commit": "b" * 40,
                         "skillFolderHash": "a" * 40, "skillPath": f"{name}/SKILL.md"}
                  for name, source in (("Curated Skill", "fixture/shared"),
                                       ("ordinary", "fixture/shared"),
                                       ("held-only", "fixture/held"))}
        self.holds = self.root / "config/skills-refresh-holds.json"
        for name in ("curated-skill", "ordinary", "held-only"):
            folder = self.root / "agents/skills" / name
            folder.mkdir()
            (folder / "SKILL.md").write_bytes(b"local curated content\n")
        for key, name in (("Curated Skill", "curated-skill"), ("ordinary", "ordinary"),
                          ("held-only", "held-only")):
            skills[key]["skillFolderHash"] = git_tree_hash(self.root / "agents/skills" / name)
        (self.root / "agents/.skill-lock.json").write_text(json.dumps({"skills": skills}), encoding="utf-8")
        self.holds.write_text(json.dumps({
            key: self.pin(skills[key], reason)
            for key, reason in (("Curated Skill", "local 'name' and description"),
                                ("held-only", "local launcher"))
        }), encoding="utf-8")
        installer = self.root / "installer"
        installer.write_text('''#!/usr/bin/env bash
set -eu
printf '%s\\n' "$*" >> "$FIXTURE_ROOT/calls"
# Model the upstream overwrite, including a failure after a partial update.
for name in "$@"; do
  if [ "$name" = ordinary ]; then
    printf 'new upstream content\\n' > "$FIXTURE_ROOT/agents/skills/ordinary/SKILL.md"
  fi
  if [ "$name" = 'Curated Skill' ] || [ "$name" = held-only ]; then
    echo 'curated selector reached installer' >&2
    exit 99
  fi
done
exit "${FIXTURE_EXIT:-0}"
''', encoding="utf-8")
        installer.chmod(0o755)
        self.env = dict(os.environ, NPX=installer.as_posix(), PYTHON_BIN=sys.executable,
                        FIXTURE_ROOT=self.root.as_posix(), PYTHONIOENCODING="utf-8")
        result = self.generate()
        self.assertEqual(result.returncode, 0, result.stderr)

    @staticmethod
    def pin(entry, reason):
        return {"reason": reason, "commit": entry["commit"],
                "skillFolderHash": entry["skillFolderHash"]}

    def generate(self):
        return subprocess.run([sys.executable, str(self.root / "scripts/gen-skillsfile.py")],
                              capture_output=True, text=True, encoding="utf-8", env=self.env)

    def refresh(self):
        command = [BASH, str(self.root / "Skillsfile")]
        if os.name == "nt" and "FIXTURE_COMMANDS" in self.env:
            # Git Bash startup can prepend its own tools to the inherited PATH.
            command = [BASH, "-c",
                       'export PATH="$(cygpath -u "$FIXTURE_COMMANDS"):$PATH"; exec bash "$1"',
                       "fixture", str(self.root / "Skillsfile")]
        return subprocess.run(command, cwd=self.root.parent,
                              env=self.env, capture_output=True, text=True, encoding="utf-8")

    def assert_curated_unchanged(self):
        for name in ("curated-skill", "held-only"):
            self.assertEqual((self.root / "agents/skills" / name / "SKILL.md").read_bytes(),
                             b"local curated content\n")

    def shadcn_fixture(self):
        folder = self.root / "agents/skills/shadcn"
        folder.mkdir()
        (folder / "SKILL.md").write_bytes(b"original")
        lock = self.root / "agents/.skill-lock.json"
        data = json.loads(lock.read_bytes())
        data["skills"]["shadcn"] = {
            "source": "shadcn-ui/ui", "sourceType": "github", "commit": "a" * 40,
            "skillPath": "skills/shadcn/SKILL.md", "skillFolderHash": git_tree_hash(folder),
        }
        lock.write_text(json.dumps(data))
        records = self.root / "config/skill-install-resources.json"
        records.write_text(json.dumps({"version": 1, "resources": [
            {"source": "fixture/other", "path": "agents/docs/example", "sha256": "c" * 64},
            {"source": "shadcn-ui/ui", "commit": "a" * 40, "sourcePath": "skills/shadcn/SKILL.md",
             "path": "agents/skills/shadcn/SKILL.md", "sha256": hashlib.sha256(b"original").hexdigest()},
        ]}))
        self.assertEqual(self.generate().returncode, 0)
        return folder, lock, records

    def test_shadcn_refresh_updates_only_verified_resources(self):
        folder, lock, records = self.shadcn_fixture()
        before, old_lock = records.read_bytes(), lock.read_bytes()
        data = json.loads(old_lock)
        source = folder / "SKILL.md"
        source.write_bytes(b"updated")
        data["skills"]["shadcn"].update(commit="d" * 40, skillFolderHash=git_tree_hash(folder))
        (self.root / "next-lock").write_text(json.dumps(data))
        source.write_bytes(b"original")
        (self.root / "installer").write_text("""#!/usr/bin/env bash
set -eu
if [[ "$*" == *shadcn-ui/ui* ]]; then
  printf updated > "$FIXTURE_ROOT/agents/skills/shadcn/SKILL.md"
  cp "$FIXTURE_ROOT/next-lock" "$FIXTURE_ROOT/agents/.skill-lock.json"
  exit "$FIXTURE_EXIT"
fi
""")
        self.env["FIXTURE_EXIT"] = "17"
        self.assertEqual(self.refresh().returncode, 17)
        self.assertEqual(records.read_bytes(), before)
        check = [sys.executable, str(self.root / "scripts/gen-skillsfile.py"), "--check"]
        self.assertNotEqual(subprocess.run(check, capture_output=True).returncode, 0)
        self.assertEqual(records.read_bytes(), before)
        result = self.generate()
        self.assertEqual(result.returncode, 0, result.stderr)
        synced = records.read_bytes()
        expected = json.loads(before)
        expected["resources"][1].update(commit="d" * 40, sha256=hashlib.sha256(b"updated").hexdigest())
        self.assertEqual(json.loads(synced), expected)
        # Replay a successful install without relying on a subsequent Make target.
        source.write_bytes(b"original")
        lock.write_bytes(old_lock)
        records.write_bytes(before)
        self.env["FIXTURE_EXIT"] = "0"
        for _ in range(2):
            result = self.refresh()
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(records.read_bytes(), synced)
            self.assert_curated_unchanged()

    def test_shadcn_cli_folder_hash_validates_content_and_modes(self):
        folder, lock, records = self.shadcn_fixture()
        source = folder / "SKILL.md"
        source.write_bytes(b"updated\r\n")
        (folder / "notes").mkdir()
        binary = folder / "notes/data.bin"
        binary.write_bytes(b"\0bin\r\n")
        data = json.loads(lock.read_bytes())
        # Captured from skills 1.12.2 computeSkillFolderHash on these two files.
        data["skills"]["shadcn"].update(
            commit="c" * 40, skillFolderHash="f1cc65c505d38233d429e13156b5b411e189bd78c50279c6df2d29b0952c9215")
        lock.write_text(json.dumps(data))
        rows = json.loads(records.read_bytes())
        rows["resources"].append({"source": "shadcn-ui/ui", "commit": "a" * 40,
                                  "path": "agents/skills/shadcn/notes/data.bin",
                                  "sourcePath": "skills/shadcn/notes/data.bin", "sha256": "0" * 64})
        records.write_text(json.dumps(rows))
        result = self.generate()
        self.assertEqual(result.returncode, 0, result.stderr)
        saved = records.read_bytes()
        rows = json.loads(saved)["resources"]
        self.assertEqual(rows[1]["sha256"], hashlib.sha256(b"updated\n").hexdigest())
        self.assertEqual(rows[2]["sha256"], hashlib.sha256(binary.read_bytes()).hexdigest())
        self.assertEqual(rows[2]["commit"], "c" * 40)
        source.write_bytes(b"updated\n")
        self.assertEqual(self.generate().returncode, 0)
        binary.write_bytes(b"\0bin\n")
        self.assertNotEqual(self.generate().returncode, 0)
        binary.write_bytes(b"\0bin\r\n")
        if os.name != "nt":
            source.chmod(0o755)
            self.assertNotEqual(self.generate().returncode, 0)
        self.assertEqual(records.read_bytes(), saved)

    @unittest.skipUnless(shutil.which("git"), "Git attributes fixture")
    def test_shadcn_git_tree_syncs_lf_checksums_from_crlf_checkout(self):
        folder, lock, records = self.shadcn_fixture()
        subprocess.run(["git", "-C", str(self.root), "init", "-q"], check=True)
        (self.root / ".gitattributes").write_bytes(b"* text=auto eol=lf\n*.bin -text\n")
        binary = folder / "sample.bin"
        binary.write_bytes(b"raw\r\n")
        manifest = json.loads(records.read_bytes())
        manifest["resources"].append({"source": "shadcn-ui/ui", "commit": "a" * 40,
                                      "path": "agents/skills/shadcn/sample.bin",
                                      "sourcePath": "skills/shadcn/sample.bin", "sha256": "0" * 64})
        records.write_text(json.dumps(manifest))
        source = folder / "SKILL.md"
        source.write_bytes(b"updated\n")
        data = json.loads(lock.read_bytes())
        data["skills"]["shadcn"].update(commit="e" * 40, skillFolderHash=git_tree_hash(folder))
        lock.write_text(json.dumps(data))
        source.write_bytes(b"updated\r\n")
        result = self.generate()
        self.assertEqual(result.returncode, 0, result.stderr)
        saved = records.read_bytes()
        rows = json.loads(saved)["resources"]
        self.assertEqual(rows[1]["sha256"], hashlib.sha256(b"updated\n").hexdigest())
        self.assertEqual(rows[2]["sha256"], hashlib.sha256(b"raw\r\n").hexdigest())
        self.assertEqual(source.read_bytes(), b"updated\r\n")
        source.write_bytes(b"updated\n")
        self.assertEqual(self.generate().returncode, 0)
        self.assertEqual(records.read_bytes(), saved)

        # The CLI treats the CRLF and LF variants of this -text file as
        # identical. Its fallback cannot vouch for the verbatim binary bytes.
        data["skills"]["shadcn"]["skillFolderHash"] = (
            "170016088dfcfe6e178738aaa7c71882fcdd408cf836daa71319d84dfdfbe28e")
        lock.write_text(json.dumps(data))
        for checkout in ("-text", "text=auto", "export"):
            with self.subTest(checkout=checkout):
                if checkout == "text=auto":
                    (self.root / ".gitattributes").write_bytes(b"* text=auto eol=lf\n")
                elif checkout == "export":
                    (self.root / ".git").rename(self.root / "fixture-git")
                result = self.generate()
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("sample.bin", result.stderr)
                self.assertEqual(records.read_bytes(), saved)

    def test_shadcn_rejects_drift_and_unreviewed_paths_without_repinning(self):
        folder, lock, records = self.shadcn_fixture()
        before = records.read_bytes()
        data = json.loads(lock.read_bytes())
        entry = data["skills"]["shadcn"]
        for field, bad in (("source", "other/repo"), ("skillPath", "other/SKILL.md"),
                           ("commit", "invalid"), ("skillFolderHash", "0" * 40)):
            with self.subTest(field=field):
                old = entry[field]
                entry[field] = bad
                lock.write_text(json.dumps(data))
                self.assertNotEqual(self.generate().returncode, 0)
                self.assertEqual(records.read_bytes(), before)
                entry[field] = old
        lock.write_text(json.dumps(data))
        (folder / "SKILL.md").write_bytes(b"local edit")
        self.assertNotEqual(self.generate().returncode, 0)
        (folder / "new.md").write_text("needs review")
        entry["skillFolderHash"] = git_tree_hash(folder)
        lock.write_text(json.dumps(data))
        self.assertNotEqual(self.generate().returncode, 0)
        self.assertEqual(records.read_bytes(), before)

    def test_shadcn_refuses_missing_and_misdirected_resource_rows(self):
        folder, lock, records = self.shadcn_fixture()
        data = json.loads(records.read_bytes())
        row = data["resources"][-1]
        for rows in ([], [row, row], [dict(row, sourcePath="skills/shadcn/other.md")],
                     [dict(row, source="other/repo")], [dict(row, path="agents/skills/shadcn/gone")]):
            with self.subTest(rows=rows):
                before = json.dumps({"version": 1, "resources": rows}).encode()
                records.write_bytes(before)
                self.assertNotEqual(self.generate().returncode, 0)
                self.assertEqual(records.read_bytes(), before)
        records.write_text(json.dumps(data))
        source = folder / "SKILL.md"
        source.rename(folder / "missing.md")
        current = json.loads(lock.read_bytes())
        current["skills"]["shadcn"]["skillFolderHash"] = git_tree_hash(folder)
        lock.write_text(json.dumps(current))
        self.assertNotEqual(self.generate().returncode, 0)
        self.assertEqual(json.loads(records.read_bytes()), data)

    def test_repeat_refresh_updates_other_skills_and_preserves_holds(self):
        for _ in range(2):
            result = self.refresh()
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("HOLD: fixture/shared / Curated Skill", result.stdout)
            self.assert_curated_unchanged()
        calls = (self.root / "calls").read_text().splitlines()
        self.assertEqual(calls, ["skills add fixture/shared --skill ordinary -g -y --agent codex"] * 2)
        self.assertEqual((self.root / "agents/skills/ordinary/SKILL.md").read_text(),
                         "new upstream content\n")

    def test_patched_hold_preserves_upstream_provenance_and_local_fix(self):
        folder = self.root / "agents/skills/curated-skill"
        source = folder / "SKILL.md"
        upstream = source.read_bytes()
        patched = b"local bug fix\n"
        source.write_bytes(patched)
        lock = self.root / "agents/.skill-lock.json"
        original_lock = lock.read_bytes()
        holds = json.loads(self.holds.read_text())
        hold = holds["Curated Skill"]
        hold["patchedFolderHash"] = git_tree_hash(folder)
        self.holds.write_text(json.dumps(holds), encoding="utf-8")

        result = self.generate()
        self.assertEqual(result.returncode, 0, result.stderr)
        result = self.refresh()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(source.read_bytes(), patched)
        self.assertEqual(lock.read_bytes(), original_lock)
        calls = (self.root / "calls").read_bytes()

        # An unmanaged refresh can restore the upstream bytes while leaving
        # the upstream lock intact. The approved local patch must still hold.
        source.write_bytes(upstream)
        result = self.refresh()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("source bytes or modes differ", result.stderr)
        self.assertEqual((self.root / "calls").read_bytes(), calls)

        source.write_bytes(patched)
        changed_lock = json.loads(original_lock)
        changed_lock["skills"]["Curated Skill"]["skillFolderHash"] = hold["patchedFolderHash"]
        lock.write_text(json.dumps(changed_lock), encoding="utf-8")
        result = self.generate()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("installed lock skillFolderHash differs", result.stderr)

        lock.write_bytes(original_lock)
        hold["patchedFolderHash"] = None
        self.holds.write_text(json.dumps(holds), encoding="utf-8")
        result = self.generate()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Invalid pinned skill refresh hold", result.stderr)

    def test_license_audit_accepts_github_source_casing_changes(self):
        lock = self.root / "agents/.skill-lock.json"
        data = json.loads(lock.read_text(encoding="utf-8"))
        data["skills"]["ordinary"]["source"] = "Fixture/Shared"
        data["skills"]["held-only"]["source"] = "Fixture/Held"
        lock.write_text(json.dumps(data), encoding="utf-8")
        (self.root / "agents/skills/source-licenses.tsv").write_text(
            "fixture/shared\tMIT\ttest license\nfixture/held\trestricted\ttest license\n",
            encoding="utf-8",
        )
        ignore = self.root / ".gitignore"
        ignore.write_text("agents/skills/held-only/\n", encoding="utf-8")
        command = [BASH, str(ROOT / "scripts/audit-skill-licenses.sh"), "--check"]
        env = dict(self.env, DOTFILES=self.root.as_posix())

        result = subprocess.run(command, env=env, capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("license-gated in .gitignore: held-only", result.stdout)

        ignore.write_text("", encoding="utf-8")
        result = subprocess.run(command, env=env, capture_output=True, text=True, encoding="utf-8")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("restricted skill(s) not gitignored", result.stderr)

    def test_license_audit_skips_claude_cache(self):
        skills = self.root / "agents/skills"
        (skills / "source-licenses.tsv").write_text(
            "fixture/shared\tMIT\tfixture\nfixture/held\tMIT\tfixture\n", encoding="utf-8")
        (self.root / ".gitignore").write_text("/agents/skills/synced/\n", encoding="utf-8")
        (skills / "synced").mkdir()
        (skills / "synced/LICENSE").write_text("All rights reserved.\n", encoding="utf-8")

        command = [BASH, str(ROOT / "scripts/audit-skill-licenses.sh"), "--check"]
        result = subprocess.run(command, env=dict(self.env, DOTFILES=self.root.as_posix()),
                                capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("skill license audit (3 skills)", result.stdout)
        self.assertNotIn("synced", result.stdout)

    def test_github_folder_hash_fallback_keeps_refresh_usable(self):
        lock = self.root / "agents/.skill-lock.json"
        data = json.loads(lock.read_text(encoding="utf-8"))
        entry = data["skills"]["ordinary"]
        entry["skillFolderHash"] = "a" * 64
        lock.write_text(json.dumps(data), encoding="utf-8")

        result = self.generate()
        self.assertEqual(result.returncode, 0, result.stderr)
        result = self.refresh()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assert_curated_unchanged()
        self.assertEqual(json.loads(lock.read_text(encoding="utf-8")), data)

        calls = (self.root / "calls").read_bytes()
        for invalid in ("", "a" * 41, "g" * 64, None):
            with self.subTest(folder_hash=invalid):
                entry["skillFolderHash"] = invalid
                lock.write_text(json.dumps(data), encoding="utf-8")
                result = self.refresh()
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("github skill 'ordinary'", result.stderr)
                self.assertEqual((self.root / "calls").read_bytes(), calls)

    def test_installer_noise_is_hidden_but_failure_diagnostics_survive(self):
        self.env["TMPDIR"] = self.root.as_posix()
        installer = self.root / "installer"
        installer.write_text('#!/usr/bin/env bash\necho noisy-banner\necho diagnostic >&2\nexit "${FIXTURE_EXIT:-0}"\n', encoding="utf-8")
        result = self.refresh()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.count("Checking skills from source: fixture/shared"), 1)
        self.assertNotIn("noisy-banner", result.stdout + result.stderr)
        self.assertNotIn("diagnostic", result.stdout + result.stderr)
        self.env["FIXTURE_EXIT"] = "17"
        result = self.refresh()
        self.assertEqual(result.returncode, 17)
        self.assertIn("noisy-banner", result.stderr)
        self.assertIn("diagnostic", result.stderr)
        self.assertIn("Skills update failed (exit 17); log:", result.stderr)
        logs = list(self.root.glob("dotfiles-skills.*"))
        self.assertEqual(len(logs), 1)
        self.assertIn("diagnostic", logs[0].read_text())

    def test_failed_installer_never_receives_curated_skills(self):
        self.env["FIXTURE_EXIT"] = "17"
        result = self.refresh()
        self.assertEqual(result.returncode, 17, result.stderr)
        self.assert_curated_unchanged()

    def test_hallmark_refresh_repairs_only_the_known_upstream_metadata(self):
        from skill_holds import HALLMARK_ORIGINAL, HALLMARK_CORRECTED
        folder = self.root / "agents/skills/hallmark"
        metadata = folder / "agents/openai.yaml"
        metadata.parent.mkdir(parents=True)
        metadata.write_bytes(HALLMARK_ORIGINAL)
        (folder / "SKILL.md").write_bytes(b"fixture")
        lock = self.root / "agents/.skill-lock.json"
        data = json.loads(lock.read_bytes())
        data["skills"]["hallmark"] = {
            "source": "Nutlope/hallmark", "sourceType": "github", "commit": "a" * 40,
            "skillPath": "skills/hallmark/SKILL.md", "skillFolderHash": git_tree_hash(folder),
        }
        self.holds.write_bytes(b"{}\n")
        # Remove the synthetic held entries so the installer exercises zero holds.
        for name in ("Curated Skill", "held-only"):
            del data["skills"][name]
        lock.write_text(json.dumps(data))
        original_lock = lock.read_bytes()
        (self.root / "upstream.yaml").write_bytes(HALLMARK_ORIGINAL)
        installer = self.root / "installer"
        installer.write_bytes(installer.read_text().replace(
            'exit "${FIXTURE_EXIT:-0}"',
            'if [[ "$*" == *Nutlope/hallmark* ]]; then\n'
            '  cp "$FIXTURE_ROOT/upstream.yaml" "$FIXTURE_ROOT/agents/skills/hallmark/agents/openai.yaml"\n'
            'fi\nexit "${FIXTURE_EXIT:-0}"').encode())
        result = self.generate()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(metadata.read_bytes(), HALLMARK_CORRECTED)
        for _ in range(2):
            result = self.refresh()
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Verified 0 pinned skill holds", result.stdout)
            self.assertEqual(metadata.read_bytes(), HALLMARK_CORRECTED)
            self.assertEqual(lock.read_bytes(), original_lock)
        self.assertEqual((self.root / "calls").read_text().count("--skill hallmark "), 2)

    def vercel_fixture(self):
        lock = self.root / "agents/.skill-lock.json"
        data = json.loads(lock.read_bytes())
        folder = self.root / "agents/skills" / VERCEL
        folder.mkdir()
        (folder / "SKILL.md").write_bytes(b"pinned skill\n")
        (folder / "metadata.json").write_bytes(b'{"version":"pinned"}\n')
        data["skills"][VERCEL] = {
            "sourceType": "github", "source": "vercel-labs/agent-skills", "commit": "b" * 40,
            "skillFolderHash": git_tree_hash(folder), "skillPath": "skills/composition-patterns/SKILL.md",
        }
        lock.write_text(json.dumps(data))
        rows = [{"source": "vercel-labs/agent-skills", "commit": "b" * 40,
                 "sourcePath": "skills/composition-patterns/" + f.name,
                 "path": f.relative_to(self.root).as_posix(),
                 "sha256": hashlib.sha256(f.read_bytes()).hexdigest()} for f in folder.iterdir()]
        rows.append({"source": "fixture/other", "path": "agents/docs/example", "sha256": "c" * 64})
        records = self.root / "config/skill-install-resources.json"
        records.write_text(json.dumps({"version": 1, "resources": rows}))
        return folder, data["skills"], records

    def test_vercel_metadata_survives_managed_refresh(self):
        folder, _, records = self.vercel_fixture()
        self.assertNotIn(VERCEL, json.loads((ROOT / "config/skills-refresh-holds.json").read_bytes()))
        before = {p.name: p.read_bytes() for p in folder.iterdir()}
        pins = records.read_bytes()
        installer = self.root / "installer"
        installer.write_text(installer.read_text().replace(
            'exit "${FIXTURE_EXIT:-0}"',
            'for name in "$@"; do\n'
            '  if [ "$name" = vercel-composition-patterns ]; then\n'
            '    rm -f "$FIXTURE_ROOT/agents/skills/$name/metadata.json"\n'
            '    exit "${FIXTURE_EXIT:-0}"\n'
            '  fi\ndone\n'), encoding="utf-8")
        result = self.generate()
        self.assertEqual(result.returncode, 0, result.stderr)
        for status in ("0", "0", "17"):
            self.env["FIXTURE_EXIT"] = status
            result = self.refresh()
            self.assertEqual(result.returncode, int(status), result.stderr)
            self.assertEqual({p.name: p.read_bytes() for p in folder.iterdir()}, before)
            self.assertEqual(records.read_bytes(), pins)
            self.assertEqual((self.root / "agents/skills/ordinary/SKILL.md").read_text(),
                             "new upstream content\n")
        self.assertEqual((self.root / "calls").read_text().count("--skill " + VERCEL), 3)

    @unittest.skipIf(os.name == "nt", "Creating symbolic links can require Windows privileges")
    def test_vercel_does_not_follow_a_linked_metadata_target(self):
        folder, skills, records = self.vercel_fixture()
        original = records.read_bytes()
        metadata = folder / "metadata.json"
        target = self.root / "outside"
        metadata.rename(target)
        metadata.symlink_to(target)
        with self.assertRaisesRegex(ValueError, "linked"):
            sync_resources(self.root, skills, VERCEL, check=False, cached=target.read_bytes())
        self.assertEqual(records.read_bytes(), original)
        self.assertTrue(metadata.is_symlink())

    def test_vercel_changed_metadata_verified_before_repinning(self):
        folder, skills, records = self.vercel_fixture()
        metadata = folder / "metadata.json"
        previous = metadata.read_bytes()
        pins = records.read_bytes()
        updated = b'{"version":"next"}\n'
        metadata.write_bytes(updated)
        (folder / "SKILL.md").write_bytes(b"new")
        skills[VERCEL].update(commit="c" * 40, skillFolderHash=git_tree_hash(folder))
        metadata.unlink()
        with patch("skill_holds.fetch_vercel_metadata", return_value=b"{}") as fetch:
            for check, failed in ((True, False), (False, True), (False, False)):
                with self.assertRaises(ValueError):
                    sync_resources(self.root, skills, VERCEL, check=check, cached=previous, failed=failed)
                self.assertFalse(metadata.exists())
                self.assertEqual(records.read_bytes(), pins)
            fetch.assert_called_once_with("c" * 40)
            fetch.return_value = updated
            sync_resources(self.root, skills, VERCEL, check=False, cached=previous)
            self.assertEqual(metadata.read_bytes(), updated)
            saved = records.read_bytes()
            rows = json.loads(saved)["resources"]
            self.assertEqual(rows[-1], json.loads(pins)["resources"][-1])
            for row in rows[:-1]:
                self.assertEqual(row["commit"], "c" * 40)
                self.assertEqual(row["sha256"], hashlib.sha256((self.root / row["path"]).read_bytes()).hexdigest())
            sync_resources(self.root, skills, VERCEL, check=True)
            sync_resources(self.root, skills, VERCEL, check=False)
            self.assertEqual(fetch.call_count, 2)
            self.assertEqual(records.read_bytes(), saved)

    def test_vercel_cli_hash_requires_independent_metadata_pin(self):
        folder, skills, records = self.vercel_fixture()
        metadata = folder / "metadata.json"
        previous = metadata.read_bytes()
        metadata.unlink()
        skills[VERCEL]["skillFolderHash"] = cli_folder_hash({"SKILL.md": (folder / "SKILL.md").read_bytes()})
        with patch("skill_holds.fetch_vercel_metadata", return_value=b'{"version":2}') as fetch:
            sync_resources(self.root, skills, VERCEL, check=False, cached=previous)
            self.assertEqual(metadata.read_bytes(), previous)
            sync_resources(self.root, skills, VERCEL, check=True)
            fetch.assert_not_called()
            metadata.unlink()
            skills[VERCEL]["commit"] = "d" * 40
            sync_resources(self.root, skills, VERCEL, check=False, cached=previous)
            fetch.assert_called_once_with("d" * 40)
            self.assertEqual(metadata.read_bytes(), fetch.return_value)
            pins = records.read_bytes()
            metadata.write_bytes(b"tampered")
            for check in (True, False):
                with self.assertRaises(ValueError):
                    sync_resources(self.root, skills, VERCEL, check=check)
            self.assertEqual(records.read_bytes(), pins)
            self.assertEqual(metadata.read_bytes(), b"tampered")

    def test_vercel_rejects_drift_before_restoration(self):
        folder, skills, records = self.vercel_fixture()
        metadata = folder / "metadata.json"
        previous = metadata.read_bytes()
        metadata.unlink()
        pins = records.read_bytes()
        with patch("skill_holds.fetch_vercel_metadata") as fetch:
            for field, bad in (("source", "other/repo"), ("skillPath", "other/SKILL.md"),
                               ("commit", "../main"), ("skillFolderHash", "bad")):
                with patch.dict(skills[VERCEL], {field: bad}), self.assertRaises(ValueError):
                    sync_resources(self.root, skills, VERCEL, check=False, cached=previous)
            data = json.loads(pins)
            data["resources"][0]["sourcePath"] = "skills/other/SKILL.md"
            records.write_text(json.dumps(data))
            with self.assertRaises(ValueError):
                sync_resources(self.root, skills, VERCEL, check=False, cached=previous)
            records.write_bytes(pins)
            (folder / "unexpected.md").write_bytes(b"unreviewed")
            with self.assertRaises(ValueError):
                sync_resources(self.root, skills, VERCEL, check=False, cached=previous)
            self.assertFalse(metadata.exists())
            self.assertEqual(records.read_bytes(), pins)
            fetch.assert_not_called()

    @unittest.skipUnless(os.name == "nt", "real CMD wrapper requires Windows")
    def test_generated_refresh_passes_one_agent_through_real_windows_wrapper(self):
        for name in ("npx-skills-windows.cmd", "summarize-skills-update.py"):
            shutil.copy2(ROOT / "scripts" / name, self.root / "scripts" / name)
        installer = self.root / "fake npx.cmd"
        installer.write_text('@echo off\necho %*>>"%FIXTURE_ROOT%/calls"\nexit /b 0\n', encoding="utf-8")
        self.env.update(NPX=(self.root / "scripts/npx-skills-windows.cmd").as_posix(),
                        NPX_REAL=str(installer))
        result = self.refresh()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        calls = (self.root / "calls").read_text().splitlines()
        self.assertEqual(calls, ["--yes skills add fixture/shared --skill ordinary -g -y --agent codex"])

    @unittest.skipUnless(os.name == "nt", "native Windows guarded npx launcher")
    def test_windows_global_update_passes_only_unheld_names(self):
        shutil.copy2(ROOT / "scripts/guard-skills.py", self.root / "scripts/guard-skills.py")
        fake_npx = self.root / "fake npx.cmd"
        fake_npx.write_bytes(b'@echo off\r\necho %*>>"%FIXTURE_ROOT%/calls"\r\nexit /b 0\r\n')
        launcher = self.root / "npx-stable.cmd"
        guard = self.root / "scripts/guard-skills.py"
        launcher.write_bytes(
            (f'@echo off\r\n"{sys.executable}" -B "{guard}" "{fake_npx}" %*\r\n'
             'exit /b %errorlevel%\r\n').encode("utf-8"))
        result = subprocess.run([str(launcher), "skills@latest", "update", "-g"], cwd=self.root,
                                env=self.env, capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((self.root / "calls").read_text().splitlines(),
                         ["skills@latest update --global ordinary"])
        self.assert_curated_unchanged()

    def test_timestamp_only_refresh_is_byte_identical_even_on_failure(self):
        lock = self.root / "agents/.skill-lock.json"
        data = json.loads(lock.read_text())
        data["skills"]["ordinary"]["updatedAt"] = "old"
        lock.write_text(json.dumps(data), encoding="utf-8")
        before = lock.read_bytes()
        installer = self.root / "installer"
        installer.write_text('''#!/usr/bin/env bash
"$PYTHON_BIN" - <<'PY'
import json, os
from pathlib import Path
path = Path(os.environ["FIXTURE_ROOT"]) / "agents/.skill-lock.json"
data = json.loads(path.read_text())
data["skills"]["ordinary"]["updatedAt"] = "new"
data["skills"]["Curated Skill"]["updatedAt"] = "new"
data["skills"]["held-only"]["updatedAt"] = "new"
if os.environ.get("FIXTURE_FIELD"):
    data["skills"]["ordinary"][os.environ["FIXTURE_FIELD"]] = "changed"
    data["skills"]["added"] = {"updatedAt": "new"}
    del data["skills"]["removed"]
    data["version"] = 5
path.write_text(json.dumps(data, indent=2) + "\\n")
PY
exit "${FIXTURE_EXIT:-0}"
''', encoding="utf-8")
        for code in ("0", "0", "17"):
            self.env["FIXTURE_EXIT"] = code
            result = self.refresh()
            self.assertEqual(result.returncode, int(code), result.stderr)
            self.assertEqual(lock.read_bytes(), before)
        for field in ("skillFolderHash", "source", "skillPath", "installedAt"):
            with self.subTest(field=field):
                mixed = json.loads(before)
                mixed["skills"]["Curated Skill"]["updatedAt"] = "unchanged"
                mixed["skills"]["removed"] = {}
                lock.write_text(json.dumps(mixed), encoding="utf-8")
                self.assertEqual(self.generate().returncode, 0)
                self.env["FIXTURE_FIELD"] = field
                result = self.refresh()
                self.assertEqual(result.returncode, 17, result.stderr)
                after = json.loads(lock.read_text())
                self.assertEqual(after["skills"]["ordinary"][field], "changed")
                self.assertEqual(after["skills"]["ordinary"]["updatedAt"], "new")
                self.assertIn("added", after["skills"])
                self.assertNotIn("removed", after["skills"])
                self.assertEqual(after["skills"]["Curated Skill"]["updatedAt"], "unchanged")
                self.assertNotIn("updatedAt", after["skills"]["held-only"])
                self.assertEqual(after["version"], 5)

    def test_snapshot_copy_failure_cleans_up_before_install(self):
        temporary = self.root / "temporary"
        temporary.mkdir()
        self.env["TMPDIR"] = temporary.as_posix()
        commands = self.root / "commands"
        commands.mkdir()
        copy = commands / "cp"
        copy.write_text("#!/usr/bin/env bash\nexit 23\n", encoding="utf-8")
        copy.chmod(0o755)
        self.env["FIXTURE_COMMANDS"] = commands.as_posix()
        # POSIX shells retain this order; Windows also prepends after Bash startup.
        self.env["PATH"] = commands.as_posix() + os.pathsep + self.env["PATH"]
        result = self.refresh()
        self.assertEqual(result.returncode, 23, result.stderr)
        self.assertFalse((self.root / "calls").exists())
        self.assertEqual(list(temporary.iterdir()), [])

    def test_normalization_failure_preserves_status_and_recovery_snapshot(self):
        lock = self.root / "agents/.skill-lock.json"
        before = lock.read_bytes()
        temporary = self.root / "temporary"
        temporary.mkdir()
        self.env["TMPDIR"] = temporary.as_posix()
        (self.root / "installer").write_text('''#!/usr/bin/env bash
printf 'invalid JSON' > "$FIXTURE_ROOT/agents/.skill-lock.json"
exit "${FIXTURE_EXIT:-0}"
''', encoding="utf-8")
        for code, expected in (("17", 17), ("0", 1)):
            lock.write_bytes(before)
            existing = set(temporary.iterdir())
            self.env["FIXTURE_EXIT"] = code
            result = self.refresh()
            self.assertEqual(result.returncode, expected, result.stderr)
            snapshots = {path for path in set(temporary.iterdir()) - existing
                         if path.name.startswith("dotfiles-skills-lock.")}
            self.assertEqual(len(snapshots), 1)
            snapshot = snapshots.pop()
            self.assertEqual(snapshot.read_bytes(), before)
            self.assertIn("pre-refresh lock retained at", result.stderr)

    def test_new_hold_blocks_stale_manifest_before_any_install(self):
        holds = json.loads(self.holds.read_text())
        lock = json.loads((self.root / "agents/.skill-lock.json").read_text())["skills"]
        holds["ordinary"] = self.pin(lock["ordinary"], "new local edit")
        self.holds.write_text(json.dumps(holds), encoding="utf-8")
        self.assertNotEqual(self.refresh().returncode, 0)
        self.assertFalse((self.root / "calls").exists())
        self.assertEqual(self.generate().returncode, 0)
        self.assertEqual(self.refresh().returncode, 0)
        self.assertFalse((self.root / "calls").exists())

    def test_releasing_holds_requires_regeneration_then_refreshes_all_selectors(self):
        self.holds.write_text("{}\n", encoding="utf-8")
        self.assertNotEqual(self.refresh().returncode, 0)
        self.assertFalse((self.root / "calls").exists())
        (self.root / "installer").write_text(
            '#!/usr/bin/env bash\nprintf "%s\\n" "$*" >> "$FIXTURE_ROOT/calls"\n',
            encoding="utf-8")
        self.assertEqual(self.generate().returncode, 0)
        result = self.refresh()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("HOLD:", result.stdout)
        self.assertEqual((self.root / "calls").read_text().splitlines(), [
            "skills add fixture/held --skill held-only -g -y --agent codex",
            "skills add fixture/shared --skill Curated Skill ordinary -g -y --agent codex",
        ])

    def test_missing_or_invalid_policy_fails_before_install(self):
        for content in ('{"typo": "unknown skill"}', '{"ordinary": ""}', '[]'):
            self.holds.write_text(content, encoding="utf-8")
            self.assertNotEqual(self.refresh().returncode, 0)
            self.assertFalse((self.root / "calls").exists())
        self.holds.unlink()
        self.assertNotEqual(self.refresh().returncode, 0)
        self.assertFalse((self.root / "calls").exists())

    def test_mac_and_windows_topgrade_cannot_bypass_holds(self):
        # Python 3.9 compatibility: TOML is simple enough to inspect this contract
        # without adding a runtime parser dependency.
        for filename in ("topgrade.toml", "topgrade-windows.toml"):
            config = (ROOT / "config" / filename).read_text(encoding="utf-8")
            disabled = config.split("disable = [", 1)[1].split("]", 1)[0]
            self.assertIn('"skills"', disabled)
            self.assertIn('"github_cli_skills"', disabled)
        self.assertIn('"Skills" = "make -C ~/.dotfiles skills-update"',
                      (ROOT / "config/topgrade.toml").read_text())


if __name__ == "__main__":
    unittest.main()
