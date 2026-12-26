#!/usr/bin/env python3
"""Verify pinned skill holds and synchronize verified skill resources."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from urllib.request import urlopen

from skill_lock_names import installed_name


# Finder writes this into any folder it displays. It is ignored by Git, so it is
# never part of a source snapshot.
FINDER_METADATA = ".DS_Store"
# Per-machine dependency and bytecode caches are never part of a source snapshot.
CACHE_NAMES = frozenset({"__pycache__", "node_modules", ".pytest_cache"})
CACHE_SUFFIXES = frozenset({".pyc", ".pyo"})
# Only formats reviewed as text may use the CLI's lossy CRLF normalization.
RESOURCE_TEXT_SUFFIXES = frozenset({".css", ".json", ".md", ".mjs", ".tsx", ".yml"})
VERCEL = "vercel-composition-patterns"
RESOURCE_SOURCES = {
    "shadcn": ("shadcn-ui/ui", "skills/shadcn"),
    VERCEL: ("vercel-labs/agent-skills", "skills/composition-patterns"),
}
HALLMARK = "hallmark"
MANAGED_SOURCES = {**RESOURCE_SOURCES, HALLMARK: ("nutlope/hallmark", "skills/hallmark")}
HALLMARK_METADATA = "agents/openai.yaml"
# Nutlope/hallmark#149. Keep both byte strings so an installed correction can
# be verified against the original lock even in a fresh, offline checkout.
HALLMARK_ORIGINAL = b"""interface:
  display_name: Hallmark
  short_description: Design skill. Pages that look made, not generated.
  default_prompts:
    - "$hallmark a landing page for <product>"
    - "$hallmark a pricing page for <product>, custom"
    - "$hallmark a signup form component"
    - "$hallmark redesign <path to a page or an app>"

policy:
  allow_implicit_invocation: true

dependencies: []
"""
HALLMARK_CORRECTED = b"""interface:
  display_name: Hallmark
  short_description: Design skill. Pages that look made, not generated.
  default_prompt: "Use $hallmark to design a landing page for my product."

policy:
  allow_implicit_invocation: true
"""

# Git records no entry for a directory that holds no files.
EMPTY_TREE = hashlib.sha1(b"tree 0\0").hexdigest()


def git_blob_oid(contents):
    return hashlib.sha1(b"blob " + str(len(contents)).encode() + b"\0" + contents).digest()


def git_checkout(root):
    # Linked worktrees have a .git file. The pre-commit export uses the real
    # index through GIT_DIR/GIT_WORK_TREE instead of copying .git.
    work_tree = os.environ.get("GIT_WORK_TREE")
    return os.path.lexists(root / ".git") or bool(
        os.environ.get("GIT_DIR") and work_tree and Path(work_tree).resolve() == root.resolve()
    )


def git_file_oid(root, path, contents):
    """Ask Git whether checkout CRLF is stored verbatim or as LF."""
    if b"\r\n" not in contents:
        return git_blob_oid(contents)
    relative = path.relative_to(root).as_posix()
    try:
        result = subprocess.run(
            ["git", "-C", str(root), "hash-object", "--path=" + relative, "--stdin"],
            input=contents, capture_output=True, timeout=10, check=True,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise ValueError(f"Could not verify Git normalization for {relative}: {error}") from error
    return bytes.fromhex(result.stdout.decode("ascii").strip())


def git_tree_hash(path, modes=None, prefix="", *, ignore_caches=False, file_oid=None, extra_file=None):
    """Return the Git tree object hash for a directory, without touching Git state."""
    modes = modes or {}
    entries = []
    # Verify a missing root file in memory before restoring it to the checkout.
    if extra_file is not None:
        filename, contents = extra_file
        name = os.fsencode(filename)
        entries.append((name, b"100644 " + name + b"\0" + git_blob_oid(contents)))
    for child in path.iterdir():
        if child.name == FINDER_METADATA and child.is_file() and not child.is_symlink():
            continue
        if ignore_caches and (child.name in CACHE_NAMES or child.suffix in CACHE_SUFFIXES):
            continue
        relative = f"{prefix}/{child.name}" if prefix else child.name
        if child.is_symlink():
            mode = b"120000"
            contents = os.fsencode(os.readlink(child))
            oid = git_blob_oid(contents)
        elif child.is_dir():
            subtree = git_tree_hash(child, modes, relative, ignore_caches=ignore_caches,
                                    file_oid=file_oid)
            if subtree == EMPTY_TREE:
                continue
            mode = b"40000"
            oid = bytes.fromhex(subtree)
        elif child.is_file():
            mode = modes.get(relative)
            if mode is None:
                mode = b"100755" if child.stat().st_mode & 0o111 else b"100644"
            contents = child.read_bytes()
            oid = file_oid(child, contents, mode) if file_oid else git_blob_oid(contents)
        else:
            raise ValueError(f"Nonregular source snapshot path: {relative}")
        name = os.fsencode(child.name)
        sort_name = name + (b"/" if mode == b"40000" else b"")
        entries.append((sort_name, mode + b" " + name + b"\0" + oid))
    body = b"".join(raw for _, raw in sorted(entries, key=lambda entry: entry[0]))
    return hashlib.sha1(b"tree " + str(len(body)).encode() + b"\0" + body).hexdigest()


def git_index_modes(root, path, *, strict=False):
    """Read tracked modes when available so Windows file-mode bits are ignored."""
    try:
        prefix = path.relative_to(root).as_posix()
        result = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-s", "-z", "--", prefix],
            capture_output=True, timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired, ValueError):
        if strict:
            raise
        return {}
    if result.returncode:
        if strict:
            raise ValueError(f"Could not read Git file modes for {prefix} (exit {result.returncode})")
        return {}
    modes = {}
    for line in result.stdout.split(b"\0"):
        match = re.match(rb"^(100644|100755|120000) [0-9a-f]+ 0\t(.+)$", line, re.DOTALL)
        if match:
            tracked_path = os.fsdecode(match.group(2))
            relative = tracked_path[len(prefix.rstrip("/")) + 1:]
            modes[relative] = match.group(1)
    return modes


def validate_resource_source(name, entry):
    source, directory = MANAGED_SOURCES[name]
    if (not isinstance(entry, dict) or entry.get("sourceType") != "github" or
            str(entry.get("source", "")).lower() != source or
            entry.get("skillPath") != directory + "/SKILL.md" or
            not re.fullmatch(r"[0-9a-f]{40}", entry.get("commit", "")) or
            not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", entry.get("skillFolderHash", ""))):
        raise ValueError(f"{name}: expected a pinned {source} snapshot at {directory}")


def fetch_vercel_metadata(commit):
    # Only a validated full revision from the managed GitHub source reaches here.
    source, directory = RESOURCE_SOURCES[VERCEL]
    url = f"https://raw.githubusercontent.com/{source}/{commit}/{directory}/metadata.json"
    with urlopen(url, timeout=20) as response:
        content = response.read()
    if not isinstance(json.loads(content), dict):
        raise ValueError(f"{VERCEL}: invalid upstream metadata.json")
    return content


def cli_folder_hash(files):
    """skills 1.12.2 hashes sorted relative UTF-8 paths, lengths and portable bytes."""
    digest = hashlib.sha256()
    for name, contents in sorted(files.items()):
        digest.update(name.encode("utf-8") + b"\0" + str(len(contents)).encode("ascii") + b"\0")
        digest.update(contents)
    return digest.hexdigest()


def resource_files(root, name, entry, metadata=None, *, original_hallmark=False):
    """Collect portable file bytes and their Git tree, optionally with a missing root file."""
    validate_resource_source(name, entry)
    folder = root / "agents/skills" / name
    if (folder.is_symlink() or not (folder / "SKILL.md").is_file() or
            any(path.is_symlink() for path in folder.rglob("*"))):
        raise ValueError(f"{name}: missing or linked source files")
    in_checkout = git_checkout(root)
    try:
        modes = git_index_modes(root, folder, strict=True) if os.name == "nt" and in_checkout else {}
    except subprocess.TimeoutExpired as error:
        raise ValueError(f"{name}: timed out verifying Git file modes") from error
    fallback = len(entry["skillFolderHash"]) == 64
    files = {}

    def hash_file(path, contents, mode):
        relative = path.relative_to(folder).as_posix()
        # The CLI hash has no mode bits. Every reviewed resource is non-executable.
        if fallback and mode != b"100644":
            raise ValueError(f"{name}: review file mode for {relative} before refresh")
        if b"\r\n" in contents:
            lf = contents.replace(b"\r\n", b"\n")
            if fallback and b"\0" not in contents:
                # The CLI normalizes every NUL-free input, even a Git -text file.
                # Git auto-detection alone cannot establish that an input is text.
                if path.suffix not in RESOURCE_TEXT_SUFFIXES:
                    raise ValueError(f"{name}: CLI hash cannot verify verbatim bytes of {relative}")
                try:
                    contents.decode("utf-8")
                except UnicodeDecodeError as error:
                    raise ValueError(f"{name}: CLI hash cannot verify binary {relative}") from error
                if in_checkout and git_file_oid(root, path, contents) != git_blob_oid(lf):
                    raise ValueError(f"{name}: CLI hash cannot verify verbatim bytes of {relative}")
                contents = lf
            elif not fallback and in_checkout:
                oid = git_file_oid(root, path, contents)
                if oid == git_blob_oid(lf):
                    contents = lf
                elif oid != git_blob_oid(contents):
                    raise ValueError(f"{name}: unsupported Git conversion for {relative}")
        if (original_hallmark and name == HALLMARK and relative == HALLMARK_METADATA
                and contents == HALLMARK_CORRECTED and mode == b"100644"):
            contents = HALLMARK_ORIGINAL
        files[relative] = contents
        return git_blob_oid(contents)

    extra = None
    if metadata is not None:
        if os.path.lexists(folder / "metadata.json"):
            raise ValueError(f"{name}: refusing to overwrite metadata.json")
        files["metadata.json"] = metadata
        extra = ("metadata.json", metadata)
    tree = git_tree_hash(folder, modes, ignore_caches=True, file_oid=hash_file, extra_file=extra)
    return tree, files


def metadata_shape_issues(metadata):
    if not isinstance(metadata, dict):
        return ["Codex metadata must be a mapping"]
    errors = []
    for section in ("interface", "dependencies", "policy"):
        if metadata.get(section) is not None and not isinstance(metadata[section], dict):
            errors.append(f"`{section}` must be a mapping/object")
    interface = metadata.get("interface")
    if isinstance(interface, dict):
        if "default_prompts" in interface:
            errors.append("unsupported `interface.default_prompts`; use `interface.default_prompt`")
        for field in ("display_name", "short_description", "default_prompt", "brand_color",
                      "icon_small", "icon_large", "icon_small_url", "icon_large_url"):
            if interface.get(field) is not None and not isinstance(interface[field], str):
                errors.append(f"`interface.{field}` must be a string")
    policy = metadata.get("policy")
    if isinstance(policy, dict) and policy.get("allow_implicit_invocation") is not None:
        if not isinstance(policy["allow_implicit_invocation"], bool):
            errors.append("`policy.allow_implicit_invocation` must be a boolean")
    dependencies = metadata.get("dependencies")
    if isinstance(dependencies, dict) and "tools" in dependencies:
        tools = dependencies["tools"]
        if not isinstance(tools, list):
            errors.append("`dependencies.tools` must be a list of mappings")
        else:
            for index, tool in enumerate(tools):
                field_prefix = f"`dependencies.tools[{index}]`"
                if not isinstance(tool, dict):
                    errors.append(
                        f"{field_prefix} must be a mapping in the dependencies.tools list of mappings"
                    )
                    continue
                for field in ("type", "value"):
                    if not isinstance(tool.get(field), str):
                        errors.append(f"`dependencies.tools[{index}].{field}` must be a string")
                for field in ("command", "description", "transport", "url"):
                    if tool.get(field) is not None and not isinstance(tool[field], str):
                        errors.append(f"`dependencies.tools[{index}].{field}` must be a string")
    return errors


def metadata_issues(raw):
    # The same safe, offline parser is used by refresh and installation checks.
    vendor = str(Path(__file__).resolve().parent / "vendor")
    if vendor not in sys.path:
        sys.path.insert(0, vendor)
    from ruamel.yaml import YAML, YAMLError
    try:
        metadata = YAML(typ="safe", pure=True).load(raw.decode("utf-8-sig"))
    except (UnicodeError, YAMLError):
        return ["invalid YAML"]
    return metadata_shape_issues(metadata)


def sync_hallmark(root, entry, *, check):
    """Apply only the reviewed Codex correction after proving the full source tree."""
    tree, files = resource_files(root, HALLMARK, entry)
    expected = entry["skillFolderHash"]
    installed = files.get(HALLMARK_METADATA)
    fallback = len(expected) == 64
    actual = cli_folder_hash(files) if fallback else tree
    # Prefer a direct match, including when upstream ships the same correction.
    if actual != expected and installed == HALLMARK_CORRECTED:
        tree, original = resource_files(root, HALLMARK, entry, original_hallmark=True)
        actual = cli_folder_hash(original) if fallback else tree
    if actual != expected:
        raise ValueError("hallmark: installed files or modes differ from the locked tree")
    if installed != HALLMARK_ORIGINAL:
        if installed is not None and installed != HALLMARK_CORRECTED:
            issues = metadata_issues(installed)
            if issues:
                raise ValueError("hallmark: review changed upstream metadata: " + ", ".join(issues))
        return
    if check:
        raise ValueError("hallmark: Codex metadata needs its compatibility patch; run make skills-manifest")
    path = root / "agents/skills" / HALLMARK / HALLMARK_METADATA
    if path.is_symlink() or path.read_bytes() != HALLMARK_ORIGINAL or path.stat().st_mode & 0o111:
        raise ValueError("hallmark: refusing to patch unexpected metadata bytes or mode")
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        pending = Path(tmp) / path.name
        pending.write_bytes(HALLMARK_CORRECTED)
        pending.chmod(path.stat().st_mode & 0o777)
        pending.replace(path)


def vercel_metadata(root, entry, row, cached, *, check, failed, installed):
    """Return verified metadata bytes, never trusting a CLI hash for this file."""
    expected = entry["skillFolderHash"]
    fallback = len(expected) == 64
    same_revision = row["commit"] == entry["commit"]
    if installed is not None:
        if fallback and same_revision:
            if hashlib.sha256(installed).hexdigest() != row["sha256"]:
                raise ValueError(f"{VERCEL}: metadata.json differs from its pinned checksum")
        elif fallback:
            if check or failed or installed != fetch_vercel_metadata(entry["commit"]):
                raise ValueError(f"{VERCEL}: unverified metadata.json for this revision")
        return installed

    if check:
        raise ValueError(f"{VERCEL}: missing metadata.json; run make skills-manifest")
    if cached is not None:
        if hashlib.sha256(cached).hexdigest() != row["sha256"]:
            cached = cached.replace(b"\r\n", b"\n")
        if hashlib.sha256(cached).hexdigest() != row["sha256"]:
            raise ValueError(f"{VERCEL}: previous metadata.json differs from its record")
        if fallback and same_revision:
            return cached
        if not fallback and resource_files(root, VERCEL, entry, cached)[0] == expected:
            return cached
    if failed:
        raise ValueError(f"{VERCEL}: failed install left an incomplete tree")
    content = fetch_vercel_metadata(entry["commit"])
    if fallback and same_revision and hashlib.sha256(content).hexdigest() != row["sha256"]:
        raise ValueError(f"{VERCEL}: upstream metadata.json differs from its pinned checksum")
    if not fallback and resource_files(root, VERCEL, entry, content)[0] != expected:
        raise ValueError(f"{VERCEL}: restored metadata.json does not match the locked tree")
    return content


def sync_resources(root, skills, name, *, check, cached=None, failed=False):
    """Only restore an omitted file and refresh records for a verified snapshot."""
    entry = skills.get(name)
    source, directory = RESOURCE_SOURCES[name]
    prefix = f"agents/skills/{name}/"
    manifest = root / "config/skill-install-resources.json"
    if manifest.is_symlink():
        raise ValueError(f"{name}: refusing to replace a linked resource manifest")
    data = json.loads(manifest.read_bytes())
    if data.get("version") != 1:
        raise ValueError(f"{name}: unsupported resource manifest version")
    tree, files = resource_files(root, name, entry)
    expected = entry["skillFolderHash"]
    fallback = len(expected) == 64
    rows = {}
    for row in data["resources"]:
        path = row["path"]
        if row["source"] != source and not path.startswith(prefix):
            continue
        relative = path[len(prefix):]
        if (row["source"] != source or not path.startswith(prefix) or relative in rows or
                row["sourcePath"] != directory + "/" + relative):
            raise ValueError(f"{name}: review missing, duplicate or mismatched resource {path}")
        rows[relative] = row

    missing = name == VERCEL and "metadata.json" not in files
    actual_paths = set(files) | ({"metadata.json"} if missing else set())
    if actual_paths != set(rows) or (name == VERCEL and "metadata.json" not in rows):
        raise ValueError(f"{name}: review resource paths before refresh: {sorted(actual_paths ^ set(rows))}")

    # skills excludes metadata.json from its SHA-256 hash as well as its copy.
    # In that case the same-commit resource record is the offline metadata pin.
    if fallback:
        included = {path: content for path, content in files.items()
                    if name != VERCEL or path != "metadata.json"}
        if cli_folder_hash(included) != expected:
            raise ValueError(f"{name}: installed files or modes differ from the locked tree")
    elif not missing and tree != expected:
        raise ValueError(f"{name}: installed files or modes differ from the locked tree")
    if name == VERCEL:
        files["metadata.json"] = vercel_metadata(
            root, entry, rows["metadata.json"], cached, check=check, failed=failed,
            installed=files.get("metadata.json"),
        )

    changed = False
    for path, row in rows.items():
        digest = hashlib.sha256(files[path]).hexdigest()
        if row["commit"] != entry["commit"] or row["sha256"] != digest:
            row.update(commit=entry["commit"], sha256=digest)
            changed = True
    if changed and check:
        raise ValueError(f"{name}: stale resource pins; run make skills-manifest")
    if missing:
        target = root / prefix / "metadata.json"
        with target.open("xb") as output:
            output.write(files["metadata.json"])
    if not changed or failed:
        return
    # A same-filesystem replacement leaves the old records intact on write failure.
    with tempfile.TemporaryDirectory(dir=manifest.parent) as tmp:
        pending = Path(tmp) / manifest.name
        pending.write_bytes((json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
        pending.chmod(manifest.stat().st_mode & 0o777)
        pending.replace(manifest)


def load_holds(root, lock=None, *, verify_trees=True):
    if lock is None:
        lock = json.loads((root / "agents/.skill-lock.json").read_text(encoding="utf-8"))["skills"]
    policy = json.loads((root / "config/skills-refresh-holds.json").read_text(encoding="utf-8"))
    if not isinstance(policy, dict):
        raise ValueError("Skill refresh holds must be an object")
    reasons = {}
    for name, entry in policy.items():
        if (name not in lock or not isinstance(entry, dict) or
                set(entry) not in ({"reason", "commit", "skillFolderHash"},
                                   {"reason", "commit", "skillFolderHash", "patchedFolderHash"}) or
                not isinstance(entry.get("reason"), str) or not entry["reason"].strip() or
                any(not isinstance(entry.get(field), str) or not re.fullmatch(r"[0-9a-f]{40}", entry[field])
                    for field in entry.keys() - {"reason"})):
            raise ValueError(f"Invalid pinned skill refresh hold: {name!r}")
        for field in ("commit", "skillFolderHash"):
            if lock[name].get(field) != entry[field]:
                raise ValueError(f"HOLD: {name}: installed lock {field} differs from the approved pin")
        if verify_trees:
            folder = root / "agents/skills" / installed_name(name, root / "agents/skills")
            if folder.parent != root / "agents/skills" or folder.is_symlink() or not (folder / "SKILL.md").is_file():
                raise ValueError(f"HOLD: {name}: approved snapshot is missing or linked")
            modes = git_index_modes(root, folder) if os.name == "nt" else {}
            # Local corrections keep the lock's upstream provenance and pin the
            # approved patched bytes separately in the hold policy.
            expected_tree = entry.get("patchedFolderHash", entry["skillFolderHash"])
            if git_tree_hash(folder, modes, ignore_caches=True) != expected_tree:
                raise ValueError(f"HOLD: {name}: source bytes or modes differ from the approved pin")
        reasons[name] = entry["reason"]
    return reasons


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    try:
        holds = load_holds(args.root)
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"Skill hold check failed: {error}", file=sys.stderr)
        print("Review the pinned hold and restore its approved snapshot and lock before refreshing.", file=sys.stderr)
        return 1
    print(f"Verified {len(holds)} pinned skill holds")
    return 0


if __name__ == "__main__":
    sys.exit(main())
