#!/usr/bin/env python3
"""Check installed skill resources; optionally probe the versioned local engine.

Checks are offline and read-only. Installation flags permit engine or browser
dependency downloads. Never run a skill workflow as an installation check.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys


# Shared Git tree verification is also used for the refresh holds.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from skill_holds import (
    CACHE_NAMES, CACHE_SUFFIXES, FINDER_METADATA, git_checkout, git_file_oid,
    git_tree_hash, git_index_modes, load_holds, RESOURCE_SOURCES, VERCEL,
    resource_files, cli_folder_hash, sync_resources, HALLMARK, sync_hallmark, metadata_issues,
)
from skill_lock_names import installed_name


def check_ignored_skill_files(root, names):
    """Report files of locked skills that Git ignores and does not track.

    Gated skill directories are ignored and force-added. A refresh that adds a
    file there never appears in `git status`, so the committed snapshot would
    fall behind its lock while the installed copy still verifies.
    """
    prefix = "agents/skills"
    if not git_checkout(root):
        return []
    try:
        result = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-z", "--others", "--ignored",
             "--exclude-standard", "--", prefix],
            capture_output=True, timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        return [f"Could not inspect ignored locked skill files with Git: {error}"]
    if result.returncode:
        return [f"Could not inspect ignored locked skill files with Git (exit {result.returncode})"]
    errors = []
    for raw_path in filter(None, result.stdout.split(b"\0")):
        path = os.fsdecode(raw_path)
        parts = Path(path).relative_to(prefix).parts
        if len(parts) < 2 or parts[0] not in names:
            continue
        if (parts[-1] == FINDER_METADATA or Path(parts[-1]).suffix in CACHE_SUFFIXES
                or CACHE_NAMES.intersection(parts)):
            continue
        errors.append(
            f"{path}: Git ignores this file inside a locked skill and does not track it; "
            "track it with `git add -f` or remove it"
        )
    return errors


def check_locked_snapshots(root, lock, *, include_resources=False):
    """Check complete installed trees, including files absent from a checkout."""
    skills = root / "agents/skills"
    holds_path = root / "config/skills-refresh-holds.json"
    holds = {}
    if holds_path.is_file():
        load_holds(root, lock["skills"], verify_trees=False)
        holds = json.loads(holds_path.read_text(encoding="utf-8"))
    in_checkout = git_checkout(root)

    errors = []
    for name, entry in lock["skills"].items():
        expected = holds.get(name, {}).get("patchedFolderHash", entry.get("skillFolderHash"))
        if name == HALLMARK or name in RESOURCE_SOURCES:
            try:
                if name == HALLMARK:
                    sync_hallmark(root, entry, check=True)
                elif include_resources or name == VERCEL:
                    sync_resources(root, lock["skills"], name, check=True)
                else:
                    tree, files = resource_files(root, name, entry)
                    if (cli_folder_hash(files) if len(expected) == 64 else tree) != expected:
                        errors.append(f"{name}: installed files or modes differ from the locked tree")
            except (OSError, ValueError, KeyError, TypeError) as error:
                errors.append(str(error))
            if name not in holds:
                continue
        if expected is None:  # Legacy records may not have an upstream tree pin.
            continue
        if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{40}", expected):
            errors.append(f"{name}: invalid locked Git tree hash")
            continue
        folder = skills / installed_name(name, skills)
        if folder.parent != skills or folder.is_symlink() or not (folder / "SKILL.md").is_file():
            errors.append(f"{name}: locked source snapshot is missing or linked")
            continue
        try:
            modes = git_index_modes(root, folder, strict=True) if os.name == "nt" and in_checkout else {}
        except (OSError, subprocess.SubprocessError, ValueError) as error:
            errors.append(f"{name}: could not verify Git file modes: {error}")
            continue
        actual = git_tree_hash(folder, modes, ignore_caches=True)
        if actual != expected and in_checkout:
            try:
                actual = git_tree_hash(folder, modes, ignore_caches=True,
                                       file_oid=lambda path, data, mode: git_file_oid(root, path, data))
            except (OSError, subprocess.SubprocessError, ValueError) as error:
                errors.append(f"{name}: could not verify Git-normalized snapshot: {error}")
                continue
        if actual != expected:
            errors.append(f"{name}: source tree differs from the locked snapshot or approved hold; restore all pinned files")
    return errors


def check_init_rulebook_snapshot(root, lock):
    entry = lock.get("skills", {}).get("init-rulebook")
    if not entry:
        return []
    errors = []
    if not entry.get("skillPath", "").endswith("/SKILL.md"):
        return ["init-rulebook: lock skillPath must identify a SKILL.md"]
    skill_dir = root / "agents/skills/init-rulebook"
    if skill_dir.is_symlink() or not (skill_dir / "SKILL.md").is_file():
        return errors + ["init-rulebook: locked source snapshot is missing"]
    expected = entry.get("skillFolderHash", "")
    if not re.fullmatch(r"[0-9a-f]{40}", expected):
        return errors + ["init-rulebook: lock does not contain a valid Git tree hash"]
    holds_path = root / "config/skills-refresh-holds.json"
    if holds_path.is_file():
        try:
            # Verify independent hold provenance before accepting an explicitly
            # pinned local correction to the first-party loader.
            load_holds(root, lock["skills"], verify_trees=False)
            hold = json.loads(holds_path.read_text(encoding="utf-8")).get("init-rulebook", {})
            expected = hold.get("patchedFolderHash", expected)
        except (OSError, ValueError, KeyError) as error:
            return errors + [f"init-rulebook: invalid refresh hold: {error}"]
    modes = git_index_modes(root, skill_dir) if os.name == "nt" else {}
    actual = git_tree_hash(skill_dir, modes)
    if actual != expected:
        errors.append("init-rulebook: vendored tree differs from the locked source snapshot or approved refresh hold")
    return errors


def check_optional_metadata(root, names):
    errors = []
    for skill in sorted(names):
        path = root / "agents/skills" / skill / "agents/openai.yaml"
        if path.is_file():
            errors.extend(f"{path.relative_to(root)}: {issue}" for issue in metadata_issues(path.read_bytes()))
    return errors


def check_resources(root):
    errors = []
    skills_dir = root / "agents/skills"
    lock = json.loads((root / "agents/.skill-lock.json").read_text())
    for name in lock["skills"]:
        if not (skills_dir / installed_name(name, skills_dir) / "SKILL.md").is_file():
            errors.append(f"{name}: SKILL.md is missing")
    errors.extend(check_init_rulebook_snapshot(root, lock))
    errors.extend(check_ignored_skill_files(root, {installed_name(name, skills_dir) for name in lock["skills"]}))
    errors.extend(check_locked_snapshots(root, lock, include_resources=True))
    manifest = json.loads((root / "config/skill-install-resources.json").read_bytes())
    for entry in manifest["resources"]:
        managed = next((name for name in RESOURCE_SOURCES
                        if entry["path"].startswith(f"agents/skills/{name}/")), None)
        if managed:
            if managed not in lock["skills"]:
                errors.append(f"{managed}: missing installer lock for reviewed resources")
                break
            continue  # Already checked against the portable bytes used by refresh.
        target = root / entry["path"]
        if not target.is_file():
            errors.append(f"{entry['path']}: required external skill resource is missing")
        elif hashlib.sha256(target.read_bytes()).hexdigest() != entry["sha256"]:
            errors.append(f"{entry['path']}: resource checksum differs from its source record")
    claude_cache = skills_dir / "synced"
    for current, directories, files in os.walk(skills_dir):
        directory = Path(current)
        directories[:] = [name for name in directories if directory / name != claude_cache]
        for name in directories + files:
            target = directory / name
            if target != claude_cache and target.is_symlink() and not target.exists():
                errors.append(f"{target.relative_to(root)}: broken symlink")
    errors.extend(check_optional_metadata(root, lock["skills"]))
    return errors


def check_engine(root, engine_home):
    scripts = root / "agents/skills/impeccable/scripts"
    version = (scripts / "VERSION").read_text().strip()
    if not re.fullmatch(r"\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?", version):
        return ["Impeccable: invalid engine VERSION"]
    os_name = {"Darwin": "darwin", "Linux": "linux", "Windows": "windows"}.get(platform.system())
    arch = {"arm64": "arm64", "aarch64": "arm64", "x86_64": "x64", "AMD64": "x64"}.get(platform.machine())
    if not os_name or not arch:
        return ["Impeccable: unsupported platform for the engine readiness check"]
    name = "impeccable.exe" if os_name == "windows" else "impeccable"
    candidates = [scripts / "bin" / f"{os_name}-{arch}" / name, engine_home / "bin" / version / name]
    if os.environ.get("IMPECCABLE_BIN"):
        candidates.insert(0, Path(os.environ["IMPECCABLE_BIN"]))
    for binary in candidates:
        if not binary.is_file():
            continue
        if not os.access(binary, os.X_OK):
            return [f"Impeccable engine {version}: installed binary is not executable"]
        try:
            result = subprocess.run(
                [str(binary), "engine-probe"], capture_output=True, text=True, timeout=10,
                env=dict(os.environ, IMPECCABLE_LAUNCHER_PROBE="1"),
            )
        except (OSError, subprocess.TimeoutExpired):
            return [f"Impeccable engine {version}: handshake could not run"]
        if result.returncode or result.stdout.strip() != f"impeccable-engine {version}":
            return [f"Impeccable engine {version}: handshake/version mismatch"]
        return []
    return [f"Impeccable engine {version} is missing; run: make skills-engine"]


def install_engine(root, engine_home):
    """Idempotent setup; the vendored launcher owns downloads and checksums."""
    errors = check_engine(root, engine_home)
    if not errors:
        return []
    scripts = root / "agents/skills/impeccable/scripts"
    version = (scripts / "VERSION").read_text().strip()
    if not re.fullmatch(r"\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?", version):
        return errors
    if platform.system() == "Windows":
        return ["On Windows run: dot skill-engine -Apply"]
    env = dict(os.environ, IMPECCABLE_HOME=str(engine_home.resolve()))
    env.pop("IMPECCABLE_LAUNCHER_PROBE", None)
    try:
        result = subprocess.run(
            ["sh", str(scripts / "impeccable"), "engine-probe"],
            env=env, capture_output=True, text=True, timeout=180,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return [f"Impeccable engine setup could not complete: {exc}"]
    if result.returncode or result.stdout.strip() != f"impeccable-engine {version}":
        detail = result.stderr.strip() or result.stdout.strip()
        return [f"Impeccable engine {version} setup failed (exit {result.returncode}): {detail}",
                "Check network access, cache permissions and IMPECCABLE_BIN/PATH overrides; retry: make skills-engine"]
    return check_engine(root, engine_home)


def check_browser_dependency(root):
    dependency = root / "agents/skills/fluid-functionalism/scripts/node_modules/playwright-core/package.json"
    if not dependency.is_file():
        return ["Fluid Functionalism: playwright-core is missing; run: make skills-browser"]
    node = Path.home() / ".local/bin/node-stable"
    if not node.is_file() and platform.system() == "Windows":
        node = Path(shutil.which("node") or str(node))
    if not node.is_file():
        return ["Fluid Functionalism: stable Node is missing; run: make shims"]
    try:
        result = subprocess.run(
            [str(node), "--input-type=module", "-e",
             'import {createRequire} from "node:module"; '
             'import {join} from "node:path"; '
             'const {chromium} = createRequire(join(process.argv[1], "audit.mjs"))("playwright-core"); '
             'if (typeof chromium?.launch !== "function") throw new Error("Chromium launcher unavailable");',
             str(dependency.parents[2])],
            capture_output=True, text=True, timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return [f"Fluid Functionalism: dependency check could not run: {exc}"]
    if result.returncode:
        return ["Fluid Functionalism: playwright-core cannot load its Chromium launcher; run: make skills-browser"]
    return []


def install_browser_dependency(root):
    """Use the stable Node/npm pair and leave vendored source and locks untouched."""
    scripts = root / "agents/skills/fluid-functionalism/scripts"
    node = Path.home() / ".local/bin/node-stable"
    npx = Path.home() / ".local/bin/npx-stable-real"
    legacy_npx = npx.with_name("npx-stable")
    if (not npx.exists() and node.is_symlink() and legacy_npx.is_symlink()
            and legacy_npx.readlink() == node.readlink().with_name("npx")):
        npx = legacy_npx
    npm = npx.resolve().with_name("npm-cli.js")
    if not node.is_file() or not npm.is_file():
        return ["Fluid Functionalism: stable Node/npm are missing; run: make shims"]
    if not (scripts / "package.json").is_file():
        return ["Fluid Functionalism: scripts/package.json is missing; restore the managed skill first"]
    try:
        result = subprocess.run(
            [str(node), str(npm), "install", "--prefix", str(scripts),
             "--ignore-scripts", "--no-package-lock", "--no-audit", "--no-fund"],
            capture_output=True, text=True, timeout=180,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return [f"Fluid Functionalism: dependency installation could not complete: {exc}"]
    if result.returncode:
        return [f"Fluid Functionalism: dependency installation failed (exit {result.returncode}): {result.stderr.strip()}"]
    return check_browser_dependency(root)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--runtime", action="store_true", help="also require a working version-matched Impeccable engine")
    mode.add_argument("--locked-trees-only", action="store_true", help="verify pinned skill trees and ignored files without other resource checks")
    mode.add_argument("--engine-only", action="store_true", help="check only Impeccable's engine, offline")
    mode.add_argument("--install-engine", action="store_true", help="install and verify Impeccable's pinned engine through its launcher")
    mode.add_argument("--browser-only", action="store_true", help="check Fluid Functionalism's browser dependency offline")
    mode.add_argument("--install-browser", action="store_true", help="install Fluid Functionalism's browser dependency without lifecycle scripts")
    parser.add_argument("--engine-home", type=Path, default=Path(os.environ.get("IMPECCABLE_HOME", Path.home() / ".impeccable")))
    args = parser.parse_args()
    try:
        if args.locked_trees_only:
            lock = json.loads((args.root / "agents/.skill-lock.json").read_text(encoding="utf-8"))
            names = {installed_name(name, args.root / "agents/skills") for name in lock["skills"]}
            errors = check_ignored_skill_files(args.root, names) + check_locked_snapshots(args.root, lock)
            for error in errors:
                print(error, file=sys.stderr)
            if not errors:
                print("Locked skill trees verified")
            return 1 if errors else 0
        if args.browser_only or args.install_browser:
            errors = (install_browser_dependency if args.install_browser else check_browser_dependency)(args.root)
            for error in errors:
                print(error, file=sys.stderr)
            if not errors:
                print("Fluid Functionalism browser dependency verified")
            return 1 if errors else 0
        if args.engine_only or args.install_engine:
            errors = (install_engine if args.install_engine else check_engine)(args.root, args.engine_home)
            for error in errors:
                print(error, file=sys.stderr)
            if not errors:
                print("Impeccable engine verified")
            return 1 if errors else 0
        errors = check_resources(args.root)
        if args.runtime:
            errors += check_engine(args.root, args.engine_home)
            errors += check_browser_dependency(args.root)
    except (OSError, ValueError, KeyError) as exc:
        print(f"Skill installation check could not complete: {exc}", file=sys.stderr)
        return 1
    for error in errors:
        print(error, file=sys.stderr)
    if errors:
        return 1
    print("Skill installation resources verified" + ("; Impeccable engine and Fluid Functionalism dependency ready" if args.runtime else "; runtime checks: make skills-runtime"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
