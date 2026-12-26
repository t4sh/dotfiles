"""Missing resources and engines must fail instead of a lock-only clean bill."""
import importlib.util
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
import subprocess
import shutil
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("installation", ROOT / "scripts/check-skill-installation.py")
CHECK = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CHECK)


class SkillInstallationTests(unittest.TestCase):
    @unittest.skipIf(os.name == "nt", "Unix installer; Windows has its own setup command")
    def test_engine_install_then_offline_check_and_idempotent_repair(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=True):
            root = Path(tmp)
            scripts = root / "agents/skills/impeccable/scripts"
            scripts.mkdir(parents=True)
            (scripts / "VERSION").write_text("1.2.3")
            cache = root / "engine cache"
            launcher = scripts / "impeccable"
            launcher.write_text('''#!/bin/sh
set -eu
[ "$1" = engine-probe ]
[ -z "${IMPECCABLE_LAUNCHER_PROBE:-}" ]
mkdir -p "$IMPECCABLE_HOME/bin/1.2.3"
printf '#!/bin/sh\\necho impeccable-engine 1.2.3\\n' > "$IMPECCABLE_HOME/bin/1.2.3/impeccable"
chmod +x "$IMPECCABLE_HOME/bin/1.2.3/impeccable"
echo impeccable-engine 1.2.3
''')
            self.assertIn("make skills-engine", CHECK.check_engine(root, cache)[0])
            self.assertFalse(cache.exists(), "offline check must not create the cache")
            with patch.dict(os.environ, {"IMPECCABLE_LAUNCHER_PROBE": "1"}):
                self.assertEqual([], CHECK.install_engine(root, cache))
            self.assertEqual([], CHECK.check_engine(root, cache))
            # A ready engine must not invoke the installer again.
            launcher.write_text("exit 91\n")
            self.assertEqual([], CHECK.install_engine(root, cache))
            binary = cache / "bin/1.2.3/impeccable"
            binary.write_text("#!/bin/sh\necho impeccable-engine 1.2.2\n")
            self.assertIn("mismatch", CHECK.check_engine(root, cache)[0])
            self.assertIn("exit 91", CHECK.install_engine(root, cache)[0])

    @unittest.skipIf(os.name == "nt", "Unix installer; Windows has its own setup command")
    def test_engine_installer_does_not_accept_success_without_a_ready_engine(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=True):
            root = Path(tmp)
            scripts = root / "agents/skills/impeccable/scripts"
            scripts.mkdir(parents=True)
            (scripts / "VERSION").write_text("1.2.3")
            launcher = scripts / "impeccable"
            launcher.write_text("echo impeccable-engine 1.2.2\n")
            self.assertIn("setup failed", CHECK.install_engine(root, root / "cache")[0])
            launcher.write_text("echo impeccable-engine 1.2.3\n")
            self.assertIn("missing", CHECK.install_engine(root, root / "cache")[0])

    def test_engine_installer_rejects_invalid_version_before_running_launcher(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scripts = root / "agents/skills/impeccable/scripts"
            scripts.mkdir(parents=True)
            (scripts / "VERSION").write_text("../../unexpected")
            with patch.object(CHECK.subprocess, "run") as run:
                self.assertIn("invalid", CHECK.install_engine(root, root / "cache")[0])
                run.assert_not_called()

    @unittest.skipIf(os.name == "nt", "Unix launcher fixture")
    def test_offline_probe_sets_no_download_guard_and_checks_exit_status(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=True):
            root = Path(tmp)
            scripts = root / "agents/skills/impeccable/scripts"
            scripts.mkdir(parents=True)
            (scripts / "VERSION").write_text("1.2.3")
            override = root / "launcher"
            override.write_text('#!/bin/sh\n[ "$IMPECCABLE_LAUNCHER_PROBE" = 1 ] || exit 99\necho impeccable-engine 1.2.3\n')
            override.chmod(0o755)
            with patch.dict(os.environ, {"IMPECCABLE_BIN": str(override)}):
                self.assertEqual([], CHECK.check_engine(root, root / "cache"))
                with override.open("a") as stream:
                    stream.write("exit 23\n")
                self.assertIn("mismatch", CHECK.check_engine(root, root / "cache")[0])
            self.assertFalse((root / "cache").exists())

    def test_required_resource_missing_and_modified(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "agents/skills/example").mkdir(parents=True)
            (root / "agents/skills/example/SKILL.md").write_text("example")
            (root / "agents/.skill-lock.json").write_text(json.dumps({"skills": {"example": {}}}))
            (root / "config").mkdir()
            (root / "config/skill-install-resources.json").write_text(json.dumps({"resources": [{"path": "agents/CONNECTORS.md", "sha256": hashlib.sha256(b"expected").hexdigest()}]}))
            self.assertIn("missing", CHECK.check_resources(root)[0])
            resource = root / "agents/CONNECTORS.md"
            resource.write_text("wrong")
            self.assertIn("checksum", CHECK.check_resources(root)[0])
            resource.write_text("expected")
            self.assertEqual([], CHECK.check_resources(root))

    def test_hallmark_correction_requires_the_original_locked_snapshot(self):
        from skill_holds import HALLMARK_ORIGINAL, HALLMARK_CORRECTED, cli_folder_hash, sync_hallmark
        self.assertEqual(hashlib.sha256(HALLMARK_ORIGINAL).hexdigest(),
                         "0bc6fa7d573c926e8d3fe04a5afc8191096e5aa7287598a59b6c7e6321b53298")
        self.assertEqual(hashlib.sha256(HALLMARK_CORRECTED).hexdigest(),
                         "d63520f2d9be87a3fc80250f3c87f44494c534acefe739da8fd614fc7c72ac14")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            skill = root / "agents/skills/hallmark"
            metadata = skill / "agents/openai.yaml"
            metadata.parent.mkdir(parents=True)
            source = skill / "SKILL.md"
            source.write_bytes(b"fixture")
            metadata.write_bytes(HALLMARK_ORIGINAL)
            entry = {"source": "Nutlope/hallmark", "sourceType": "github",
                     "skillPath": "skills/hallmark/SKILL.md", "commit": "a" * 40}
            lock = {"skills": {"hallmark": entry}}
            upstream = CHECK.git_tree_hash(skill)
            cli_hash = cli_folder_hash({"SKILL.md": b"fixture", "agents/openai.yaml": HALLMARK_ORIGINAL})
            for digest in (upstream, cli_hash):
                with self.subTest(digest=digest):
                    entry["skillFolderHash"] = digest
                    metadata.write_bytes(HALLMARK_ORIGINAL)
                    self.assertIn("compatibility patch", CHECK.check_locked_snapshots(root, lock)[0])
                    self.assertEqual(metadata.read_bytes(), HALLMARK_ORIGINAL)
                    sync_hallmark(root, entry, check=False)
                    self.assertEqual(metadata.read_bytes(), HALLMARK_CORRECTED)
                    self.assertEqual([], CHECK.check_locked_snapshots(root, lock))
                    self.assertEqual([], CHECK.check_optional_metadata(root, ["hallmark"]))
                    self.assertEqual(entry["skillFolderHash"], digest)
                    stamp = metadata.stat().st_mtime_ns
                    sync_hallmark(root, entry, check=False)
                    self.assertEqual(metadata.stat().st_mtime_ns, stamp)
                    metadata.write_bytes(HALLMARK_CORRECTED + b"# unexpected\n")
                    with self.assertRaisesRegex(ValueError, "locked tree"):
                        sync_hallmark(root, entry, check=False)
                    metadata.write_bytes(HALLMARK_CORRECTED)
                    source.write_bytes(b"local edit")
                    self.assertTrue(CHECK.check_locked_snapshots(root, lock))
                    metadata.write_bytes(HALLMARK_ORIGINAL)
                    with self.assertRaisesRegex(ValueError, "locked tree"):
                        sync_hallmark(root, entry, check=False)
                    self.assertEqual(metadata.read_bytes(), HALLMARK_ORIGINAL)
                    source.write_bytes(b"fixture")
            for field, value in (("source", "other/hallmark"), ("skillPath", "other/SKILL.md"),
                                 ("commit", "main")):
                with patch.dict(entry, {field: value}), self.assertRaises(ValueError):
                    sync_hallmark(root, entry, check=False)
            for published in (HALLMARK_CORRECTED, b"interface: {default_prompt: Upstream}\n",
                              b"dependencies: [] # changed upstream\n"):
                metadata.write_bytes(published)
                entry["skillFolderHash"] = CHECK.git_tree_hash(skill)
                if published.startswith(b"dependencies"):
                    with self.assertRaisesRegex(ValueError, "dependencies"):
                        sync_hallmark(root, entry, check=False)
                else:
                    sync_hallmark(root, entry, check=False)
                    self.assertEqual([], CHECK.check_locked_snapshots(root, lock))
                self.assertEqual(metadata.read_bytes(), published)

    def test_new_invalid_codex_metadata_fails_with_actionable_schema_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            skill = root / "agents/skills/example/agents"
            skill.mkdir(parents=True)
            (skill / "openai.yaml").write_text(
                "interface:\n  display_name: Example\n  default_prompts:\n    - prompt\n\ndependencies: []\n"
            )

            errors = CHECK.check_optional_metadata(root, ["example"])
            self.assertEqual(2, len(errors))
            self.assertTrue(any("default_prompt" in error for error in errors))
            self.assertTrue(any("dependencies` must be a mapping/object" in error for error in errors))

            for document, issue in (
                ("interface: {default_prompt: [one, two]}", "must be a string"),
                ("policy: {allow_implicit_invocation: 'false'}", "must be a boolean"),
                ("dependencies: {tools: [bad]}", "list of mappings"),
                ("dependencies: [", "invalid YAML"),
            ):
                with self.subTest(document=document):
                    (skill / "openai.yaml").write_text(document)
                    errors = CHECK.check_optional_metadata(root, ["example"])
                    self.assertIn(issue, errors[0])

    def test_codex_metadata_accepts_nested_tools_list_with_yaml_comments_and_indentation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            metadata = root / "agents/skills/example/agents/openai.yaml"
            metadata.parent.mkdir(parents=True)
            metadata.write_text(
                "interface:\n   display_name: Example\n   default_prompt: Make a thing # visible prompt\n"
                "   icon_small_url: https://example.test/small.svg\n"
                "   icon_large_url: https://example.test/large.svg\n"
                "dependencies: # object, not sequence\n   tools:\n   - type: mcp\n"
                "     value: example\n     command: run\n     description: Fixture\n"
                "     transport: stdio\n     url: https://example.test\n"
            )

            self.assertEqual([], CHECK.check_optional_metadata(root, ["example"]))

    def test_codex_metadata_rejects_non_string_tool_fields_and_interface_urls(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            metadata = root / "agents/skills/example/agents/openai.yaml"
            metadata.parent.mkdir(parents=True)
            invalid_documents = (
                ("interface: {display_name: [bad]}", "interface.display_name"),
                ("interface: {short_description: false}", "interface.short_description"),
                ("interface: {default_prompt: [bad]}", "interface.default_prompt"),
                ("interface: {brand_color: false}", "interface.brand_color"),
                ("interface: {icon_small: [bad]}", "interface.icon_small"),
                ("interface: {icon_large: false}", "interface.icon_large"),
                ("interface: {icon_small_url: [bad]}", "interface.icon_small_url"),
                ("interface: {icon_large_url: false}", "interface.icon_large_url"),
                ("dependencies: {tools: [{type: 1, value: example}]}", "tools[0].type"),
                ("dependencies: {tools: [{type: mcp, value: false}]}", "tools[0].value"),
                ("dependencies: {tools: [{type: mcp, value: example, command: [run]}]}", "tools[0].command"),
                ("dependencies: {tools: [{type: mcp, value: example, description: 1}]}", "tools[0].description"),
                ("dependencies: {tools: [{type: mcp, value: example, transport: false}]}", "tools[0].transport"),
                ("dependencies: {tools: [{type: mcp, value: example, url: [bad]}]}", "tools[0].url"),
                ("dependencies: {tools: [{value: example}]}", "tools[0].type"),
                ("dependencies: {tools: [{type: mcp}]}", "tools[0].value"),
            )
            for document, field in invalid_documents:
                with self.subTest(field=field, document=document):
                    metadata.write_text(document)
                    errors = CHECK.check_optional_metadata(root, ["example"])
                    self.assertTrue(any(field in error for error in errors), errors)

    def test_init_rulebook_vendored_tree_matches_its_locked_source_hash(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            skill_dir = root / "agents/skills/init-rulebook"
            shutil.copytree(ROOT / "agents/skills/init-rulebook", skill_dir)
            lock = json.loads((ROOT / "agents/.skill-lock.json").read_text())
            (root / "agents").mkdir(exist_ok=True)
            (root / "agents/.skill-lock.json").write_text(json.dumps(lock))
            holds = json.loads((ROOT / "config/skills-refresh-holds.json").read_text())
            if "init-rulebook" in holds:
                (root / "config").mkdir()
                pin = root / "config/skills-refresh-holds.json"
                pin.write_text(json.dumps({"init-rulebook": holds["init-rulebook"]}))
                if "patchedFolderHash" in holds["init-rulebook"]:
                    pin.unlink()
                    self.assertTrue(CHECK.check_init_rulebook_snapshot(root, lock))
                    pin.write_text(json.dumps({"init-rulebook": holds["init-rulebook"]}))

            self.assertEqual([], CHECK.check_init_rulebook_snapshot(root, lock))
            # Browsing the folder in Finder must not look like a local patch.
            for folder in (skill_dir, skill_dir / "references"):
                (folder / ".DS_Store").write_bytes(b"finder view state")
            # Git tracks no directory that holds nothing but that file.
            (skill_dir / "visited").mkdir()
            (skill_dir / "visited/.DS_Store").write_bytes(b"finder view state")
            self.assertEqual([], CHECK.check_init_rulebook_snapshot(root, lock))
            # Only Finder's own file is exempt, not other content under that name.
            (skill_dir / "visited/.DS_Store").unlink()
            (skill_dir / "visited/.DS_Store").mkdir()
            (skill_dir / "visited/.DS_Store/payload").write_text("not Finder metadata\n")
            self.assertTrue(CHECK.check_init_rulebook_snapshot(root, lock))
            shutil.rmtree(skill_dir / "visited")
            (skill_dir / "SKILL.md").write_text((skill_dir / "SKILL.md").read_text() + "\nlocal edit\n")
            errors = CHECK.check_init_rulebook_snapshot(root, lock)
            self.assertTrue(any("vendored tree differs" in error for error in errors))

    @unittest.skipIf(os.name == "nt", "Windows symlink creation may require elevated privileges")
    def test_broken_symlink_check_skips_claude_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            skills = root / "agents/skills"
            cache = skills / "synced/account/skill"
            cache.mkdir(parents=True)
            (cache / "broken").symlink_to("missing")
            (skills / "broken").symlink_to("missing")
            (root / "agents/.skill-lock.json").write_text('{"skills": {}}')
            (root / "config").mkdir()
            (root / "config/skill-install-resources.json").write_text('{"resources": []}')

            self.assertEqual(CHECK.check_resources(root), ["agents/skills/broken: broken symlink"])

    @unittest.skipUnless(shutil.which("git"), "the index fixture needs Git")
    def test_ignored_file_in_a_locked_skill_fails_until_tracked(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            skill = root / "agents/skills/gated"
            skill.mkdir(parents=True)
            (skill / "SKILL.md").write_text("gated\n")
            (root / ".gitignore").write_text("agents/skills/gated/\nagents/skills/synced/\n")
            git = ["git", "-C", str(root)]
            subprocess.run([*git, "init", "-q"], check=True)
            subprocess.run([*git, "add", "-f", ".gitignore", "agents/skills/gated/SKILL.md"], check=True)
            self.assertEqual([], CHECK.check_ignored_skill_files(root, {"gated"}))

            # A refresh adds a file that the ignore rule keeps out of `git status`.
            recipe = skill / "recipes/new.md"
            recipe.parent.mkdir()
            recipe.write_text("new upstream recipe\n")
            # Caches, Finder metadata and unlocked folders are not snapshot content.
            (skill / "scripts/node_modules/pkg").mkdir(parents=True)
            (skill / "scripts/node_modules/pkg/index.js").write_text("module.exports = {}\n")
            (skill / "scripts/helper.pyc").write_bytes(b"bytecode")
            (skill / ".DS_Store").write_bytes(b"finder view state")
            (root / "agents/skills/synced/account").mkdir(parents=True)
            (root / "agents/skills/synced/account/SKILL.md").write_text("account cache\n")

            errors = CHECK.check_ignored_skill_files(root, {"gated"})
            self.assertEqual(len(errors), 1, errors)
            self.assertIn("agents/skills/gated/recipes/new.md", errors[0])
            self.assertIn("git add -f", errors[0])

            subprocess.run([*git, "add", "-f", str(recipe)], check=True)
            self.assertEqual([], CHECK.check_ignored_skill_files(root, {"gated"}))

    def test_ignored_file_check_skips_roots_outside_a_git_checkout(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "agents/skills/example").mkdir(parents=True)
            (root / "agents/skills/example/SKILL.md").write_text("example\n")
            self.assertEqual([], CHECK.check_ignored_skill_files(root, {"example"}))

    def test_ignored_file_check_fails_closed_in_a_checkout(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".git").mkdir()
            for failure in (OSError("Git unavailable"), subprocess.TimeoutExpired("git", 10)):
                with patch.object(CHECK.subprocess, "run", side_effect=failure):
                    self.assertIn("Could not inspect", CHECK.check_ignored_skill_files(root, {"example"})[0])
            with patch.object(CHECK.subprocess, "run", return_value=subprocess.CompletedProcess([], 128)):
                self.assertIn("exit 128", CHECK.check_ignored_skill_files(root, {"example"})[0])

    @unittest.skipUnless(shutil.which("git"), "the staged snapshot fixture needs Git")
    def test_locked_tree_detects_missing_files_in_a_staged_export_and_fresh_checkout(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "repo"
            skill = root / "agents/skills/gated"
            skill.mkdir(parents=True)
            (skill / "SKILL.md").write_bytes(b"gated\n")
            recipe = skill / "recipe.md"
            recipe.write_bytes(b"recipe\n")
            lock = {"skills": {"gated": {"skillFolderHash": CHECK.git_tree_hash(skill)}}}
            (root / "agents/.skill-lock.json").write_text(json.dumps(lock))
            (root / "config").mkdir()
            (root / "config/skill-install-resources.json").write_text('{"resources": []}')
            git = ["git", "-C", str(root)]
            subprocess.run([*git, "init", "-q"], check=True)
            subprocess.run([*git, "add", "agents/.skill-lock.json", "config", str(skill / "SKILL.md")], check=True)
            self.assertEqual([], CHECK.check_resources(root))
            export = Path(tmp) / "candidate"
            export.mkdir()
            subprocess.run([*git, "checkout-index", "--all", f"--prefix={export.as_posix()}/"], check=True)
            # Keep Git's staged-export overrides in the child process. On Windows,
            # restoring patch.dict(os.environ) can discard inherited empty values
            # such as GIT_CONFIG_VALUE_0 and break later Git invocations.
            env = dict(os.environ, GIT_DIR=str(root / ".git"), GIT_WORK_TREE=str(export))
            command = [sys.executable, str(ROOT / "scripts/check-skill-installation.py"),
                       "--root", str(export), "--locked-trees-only"]
            result = subprocess.run(command, env=env, text=True, capture_output=True)
            self.assertEqual(1, result.returncode, result.stdout + result.stderr)
            self.assertIn("source tree differs", result.stderr)
            # A new checkout can have the same incomplete tree without ignored files.
            recipe.unlink()
            self.assertIn("source tree differs", CHECK.check_resources(root)[0])
            recipe.write_bytes(b"recipe\n")
            subprocess.run([*git, "add", str(recipe)], check=True)
            self.assertEqual([], CHECK.check_resources(root))
            subprocess.run([*git, "checkout-index", "--all", "--force",
                            f"--prefix={export.as_posix()}/"], check=True)
            result = subprocess.run(command, env=env, text=True, capture_output=True)
            self.assertEqual(0, result.returncode, result.stdout + result.stderr)

    @unittest.skipIf(os.name == "nt", "Mac refresh target uses the POSIX Makefile")
    @unittest.skipUnless(shutil.which("make") and shutil.which("git"), "refresh fixture needs Make and Git")
    def test_mac_refresh_rejects_an_incomplete_locked_skill_before_runtime_setup(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for relative in ("Makefile", "scripts/gen-skillsfile.py", "scripts/skill_lock_names.py",
                             "scripts/skill_holds.py", "scripts/check-skill-installation.py",
                             "scripts/audit-skill-licenses.sh", "agents/compareskills.py"):
                target = root / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(ROOT / relative, target)
            # Exercise the actual refresh recipe without a network installer or
            # runtime downloads. The markers prove those stages stay gated.
            with (root / "Makefile").open("a", encoding="utf-8") as makefile:
                makefile.write("\nskills-engine:\n\t@touch engine-attempted\n"
                               "skills-browser:\n\t@touch browser-attempted\n")
            skill = root / "agents/skills/example"
            skill.mkdir(parents=True)
            (skill / "SKILL.md").write_bytes(b"example\n")
            reference = skill / "reference.md"
            reference.write_bytes(b"pinned reference\n")
            (skill / "LICENSE").write_bytes(b"MIT License\nSynthetic test fixture\n")
            (root / ".gitignore").write_bytes(b"")
            (root / "config").mkdir()
            (root / "config/skills-refresh-holds.json").write_bytes(b"{}\n")
            lock = {"version": 4, "skills": {"example": {
                "sourceType": "github", "source": "fixture/repo", "skillPath": "example/SKILL.md",
                "commit": "a" * 40, "skillFolderHash": CHECK.git_tree_hash(skill),
            }}}
            (root / "agents/.skill-lock.json").write_text(json.dumps(lock), encoding="utf-8")
            env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
            for name in ("MAKEFLAGS", "MFLAGS", "MAKEOVERRIDES"):
                env.pop(name, None)
            env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", PYTHONDONTWRITEBYTECODE="1")
            subprocess.run(["git", "init", "-q"], cwd=root, env=env, check=True)
            subprocess.run(["git", "add", "agents/skills/example"], cwd=root, env=env, check=True)
            (root / "Skillsfile").write_bytes(b"rm agents/skills/example/reference.md\n")
            result = subprocess.run(["make", "skills-update"], cwd=root, env=env,
                                    text=True, capture_output=True, timeout=30)
            self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("source tree differs", result.stderr)
            self.assertFalse((root / "engine-attempted").exists())
            self.assertFalse((root / "browser-attempted").exists())

            reference.write_bytes(b"pinned reference\n")
            (root / "Skillsfile").write_bytes(b":\n")
            result = subprocess.run(["make", "skills-update"], cwd=root, env=env,
                                    text=True, capture_output=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertTrue((root / "engine-attempted").exists())
            self.assertTrue((root / "browser-attempted").exists())

    @unittest.skipUnless(shutil.which("git"), "Git attributes fixture")
    def test_locked_tree_accepts_git_normalized_text_but_preserves_binary_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            skill = root / "agents/skills/example"
            skill.mkdir(parents=True)
            (skill / "SKILL.md").write_bytes(b"example\n")
            (skill / "data.bin").write_bytes(b"binary\r\n")
            lock = {"skills": {"example": {"skillFolderHash": CHECK.git_tree_hash(skill)}}}
            subprocess.run(["git", "-C", str(root), "init", "-q"], check=True)
            (root / ".gitattributes").write_text("* text=auto eol=lf\n*.bin -text\n")
            (skill / "SKILL.md").write_bytes(b"example\r\n")
            self.assertEqual([], CHECK.check_locked_snapshots(root, lock))
            (skill / "data.bin").write_bytes(b"binary\n")
            self.assertIn("source tree differs", CHECK.check_locked_snapshots(root, lock)[0])

    @unittest.skipUnless(shutil.which("git"), "Git attributes fixture")
    def test_shadcn_sync_and_checks_use_portable_resource_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "agents/skills/shadcn"
            folder.mkdir(parents=True)
            (root / "config").mkdir()
            subprocess.run(["git", "-C", str(root), "init", "-q"], check=True)
            (root / ".gitattributes").write_bytes(b"* text=auto eol=lf\n*.bin -text\n")
            files = {"SKILL.md": b"updated\n", "notes/data.bin": b"\0bin\r\n"}
            (folder / "notes").mkdir()
            rows = []
            for name, content in files.items():
                (folder / name).write_bytes(content)
                rows.append({"source": "shadcn-ui/ui", "sourcePath": "skills/shadcn/" + name,
                             "path": "agents/skills/shadcn/" + name, "commit": "d" * 40,
                             "sha256": hashlib.sha256(content).hexdigest()})
            manifest = root / "config/skill-install-resources.json"
            manifest.write_text(json.dumps({"version": 1, "resources": rows}))
            original = manifest.read_bytes()
            tree = CHECK.git_tree_hash(folder)
            source = folder / "SKILL.md"
            source.write_bytes(b"updated\r\n")
            for digest in (tree, "f1cc65c505d38233d429e13156b5b411e189bd78c50279c6df2d29b0952c9215"):
                with self.subTest(digest=digest):
                    lock = {"skills": {"shadcn": {
                        "sourceType": "github", "source": "shadcn-ui/ui",
                        "skillPath": "skills/shadcn/SKILL.md", "commit": "d" * 40,
                        "skillFolderHash": digest}}}
                    (root / "agents/.skill-lock.json").write_text(json.dumps(lock))
                    self.assertEqual([], CHECK.check_locked_snapshots(root, lock))
                    self.assertEqual([], CHECK.check_resources(root))
                    self.assertEqual(original, manifest.read_bytes())
                    source.write_bytes(b"changed\r\n")
                    self.assertTrue(CHECK.check_locked_snapshots(root, lock))
                    source.write_bytes(b"updated\r\n")
            self.assertEqual(source.read_bytes(), b"updated\r\n")
            rows[0]["sha256"] = "0" * 64
            manifest.write_text(json.dumps({"version": 1, "resources": rows}))
            self.assertEqual([], CHECK.check_locked_snapshots(root, lock))
            self.assertIn("stale resource", CHECK.check_resources(root)[0])
            (root / ".gitattributes").write_bytes(b"* text=auto eol=lf\n*.md -text\n")
            self.assertIn("SKILL.md", CHECK.check_locked_snapshots(root, lock)[0])

    @unittest.skipUnless(shutil.which("git"), "Git mode fixture")
    def test_git_index_modes_preserve_paths_with_spaces_and_non_ascii_characters(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            skill = root / "agents/skills/example"
            skill.mkdir(parents=True)
            helper = skill / "café helper.sh"
            helper.write_bytes(b"#!/bin/sh\n")
            git = ["git", "-C", str(root)]
            subprocess.run([*git, "init", "-q"], check=True)
            subprocess.run([*git, "add", "--chmod=+x", str(helper)], check=True)
            self.assertEqual({helper.name: b"100755"}, CHECK.git_index_modes(root, skill, strict=True))

    @unittest.skipIf(os.name == "nt", "shell fixture exercises the Mac/Linux binary cache")
    def test_engine_missing_wrong_version_and_ready(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=True):
            root = Path(tmp)
            scripts = root / "agents/skills/impeccable/scripts"
            scripts.mkdir(parents=True)
            (scripts / "VERSION").write_text("1.2.3")
            cache = root / "cache"
            self.assertIn("missing", CHECK.check_engine(root, cache)[0])
            binary = cache / "bin/1.2.3/impeccable"
            binary.parent.mkdir(parents=True)
            binary.write_text("#!/bin/sh\necho impeccable-engine 1.2.2\n")
            binary.chmod(0o755)
            self.assertIn("mismatch", CHECK.check_engine(root, cache)[0])
            binary.write_text("#!/bin/sh\necho impeccable-engine 1.2.3\n")
            self.assertEqual([], CHECK.check_engine(root, cache))

    def test_fluid_dependency_is_not_inferred_from_the_skill_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertIn("missing", CHECK.check_browser_dependency(root)[0])
            dependency = root / "agents/skills/fluid-functionalism/scripts/node_modules/playwright-core/package.json"
            dependency.parent.mkdir(parents=True)
            dependency.write_text('{"name":"playwright-core","main":"index.js"}')
            if not (Path.home() / ".local/bin/node-stable").is_file() and not (os.name == "nt" and shutil.which("node")):
                self.assertIn("Node is missing", CHECK.check_browser_dependency(root)[0])
                return
            self.assertIn("cannot load", CHECK.check_browser_dependency(root)[0])
            (dependency.parent / "index.js").write_text('module.exports = { chromium: { launch() {} } };')
            self.assertEqual([], CHECK.check_browser_dependency(root))

    @unittest.skipIf(os.name == "nt", "Mac stable-runtime installer fixture")
    def test_fluid_installer_repairs_dependency_without_lifecycle_scripts_or_lock(self):
        node = Path.home() / ".local/bin/node-stable"
        if not node.is_file():
            self.skipTest("stable Node is unavailable")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scripts = root / "agents/skills/fluid-functionalism/scripts"
            scripts.mkdir(parents=True)
            (scripts / "package.json").write_text('{"dependencies":{"playwright-core":"^1.55.0"}}')
            home = root / "home"
            shims = home / ".local/bin"
            shims.mkdir(parents=True)
            (shims / "node-stable").symlink_to(node.resolve())
            npm_dir = home / "npm/bin"
            npm_dir.mkdir(parents=True)
            (npm_dir / "npx-cli.js").write_text("")
            (shims / "npx-stable-real").symlink_to(npm_dir / "npx-cli.js")
            npm = npm_dir / "npm-cli.js"
            npm.write_text('''
const fs = require('node:fs');
const path = require('node:path');
const args = process.argv.slice(2);
for (const flag of ['install', '--ignore-scripts', '--no-package-lock', '--no-audit', '--no-fund']) {
  if (!args.includes(flag)) throw new Error('Missing install safeguard: ' + flag);
}
const scripts = args[args.indexOf('--prefix') + 1];
const target = path.join(scripts, 'node_modules/playwright-core');
fs.mkdirSync(target, {recursive: true});
fs.writeFileSync(path.join(target, 'package.json'), '{"main":"index.js"}');
fs.writeFileSync(path.join(target, 'index.js'), 'exports.chromium = { launch() {} };');
''')
            with patch.object(CHECK.Path, "home", return_value=home):
                self.assertIn("missing", CHECK.check_browser_dependency(root)[0])
                self.assertEqual([], CHECK.install_browser_dependency(root))
                self.assertEqual([], CHECK.check_browser_dependency(root))
                self.assertFalse((scripts / "package-lock.json").exists())
                (scripts / "node_modules/playwright-core/index.js").write_text("throw new Error('broken installation')")
                self.assertIn("cannot load", CHECK.check_browser_dependency(root)[0])
                self.assertEqual([], CHECK.install_browser_dependency(root))
                # A previously linked checkout can still use the pinned raw
                # runtime before make shims installs the new launcher.
                (shims / "npx-stable-real").unlink()
                (npm_dir / "node").symlink_to(node.resolve())
                (npm_dir / "npx").symlink_to(npm_dir / "npx-cli.js")
                (shims / "node-stable").unlink()
                (shims / "node-stable").symlink_to(npm_dir / "node")
                (shims / "npx-stable").symlink_to(npm_dir / "npx")
                (scripts / "node_modules/playwright-core/index.js").write_text("throw new Error('broken installation')")
                self.assertEqual([], CHECK.install_browser_dependency(root))
                npm.write_text("process.stderr.write('INSTALL_FAILED'); process.exit(19)")
                self.assertIn("exit 19", CHECK.install_browser_dependency(root)[0])

    def test_screenshot_helpers_resolve_the_projects_playwright(self):
        node = Path.home() / ".local/bin/node-stable"
        if not node.exists():
            found = shutil.which("node")
            if not found:
                self.skipTest("Node is unavailable")
            node = Path(found)
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            package = project / "node_modules/playwright"
            package.mkdir(parents=True)
            # A sentinel proves the project module was reached, without a browser.
            (package / "index.js").write_text("exports.chromium = { launch() { throw new Error('PROJECT_PLAYWRIGHT_LOADED'); } };\n")
            helpers = ROOT / "agents/skills/localhost-screenshots/assets/scripts"
            url = "http://localhost:3000"
            cases = {name: [url] for name in ("quick.js", "multi-breakpoint.js", "screenshot-a11y.js")}
            if "assets/scripts/capture.js" in (helpers.parents[1] / "SKILL.md").read_text():
                cases["capture.js"] = ["--base-url", url, "--out", "captures"]
            for name, args in cases.items():
                with self.subTest(name=name):
                    result = subprocess.run(
                        [str(node), str(helpers / name), *args], cwd=project,
                        capture_output=True, text=True, timeout=10,
                    )
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("PROJECT_PLAYWRIGHT_LOADED", result.stderr)

    def test_screenshot_helpers_keep_local_origin_allowlist(self):
        node = Path.home() / ".local/bin/node-stable"
        if not node.exists():
            found = shutil.which("node")
            if not found:
                self.skipTest("Node is unavailable")
            node = Path(found)
        guard = ROOT / "agents/skills/localhost-screenshots/assets/scripts/local-guard.js"
        urls = {
            "http://localhost:3000": True,
            "http://127.0.0.1:5173": True,
            "http://[::1]:3000": True,
            "https://app.localhost": True,
            "https://app.test": False,
            "https://app.localhost.example.com": False,
            "https://example.com": False,
        }
        result = subprocess.run(
            [str(node), "-e", "const {isLocalUrl}=require(process.argv[1]); "
             "console.log(JSON.stringify(Object.fromEntries(JSON.parse(process.argv[2])"
             ".map(url => [url, isLocalUrl(url)]))));", str(guard), json.dumps(list(urls))],
            capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), urls)


if __name__ == "__main__":
    unittest.main()
