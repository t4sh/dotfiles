#!/usr/bin/env python3
"""Protect dotfiles-managed global holds on direct npx skills invocations."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys

from skill_holds import (
    HALLMARK, MANAGED_SOURCES, VERCEL, load_holds, sync_hallmark, sync_resources, validate_resource_source,
)
from skill_lock_names import slugify


ROOT = Path(__file__).resolve().parents[1]
SKILL_PACKAGE = re.compile(r"(?:skills|add-skill)(?:@[^\s]+)?$")
# npx options with a separate value, before the package command.
NPX_VALUES = {"-p", "--package", "--registry", "--cache", "--userconfig",
              "--workspace", "-w", "--node-options"}


def package_index(args):
    index = 0
    skill_package_requested = False
    call_mode = False
    while index < len(args):
        arg = args[index]
        if arg == "--":
            index += 1
            break
        if not arg.startswith("-"):
            break
        if arg in ("-p", "--package"):
            if index + 1 < len(args):
                skill_package_requested |= bool(SKILL_PACKAGE.fullmatch(args[index + 1]))
            index += 2
            continue
        if arg.startswith(("--package=", "-p=")):
            skill_package_requested |= bool(SKILL_PACKAGE.fullmatch(arg.split("=", 1)[1]))
        elif arg.startswith("-p") and len(arg) > 2:
            skill_package_requested |= bool(SKILL_PACKAGE.fullmatch(arg[2:]))
        elif arg in ("-c", "--call"):
            call_mode = True
            index += 2
            continue
        elif arg.startswith("--call=") or arg.startswith("-c"):
            call_mode = True
        index += 2 if arg in NPX_VALUES else 1
    skill_command = index < len(args) and SKILL_PACKAGE.fullmatch(args[index])
    if (skill_package_requested and (call_mode or not skill_command)) or (call_mode and skill_command):
        raise ValueError("Invoke the skills package directly, e.g. npx skills update -g; npx shell calls cannot enforce holds")
    if skill_command:
        return index
    return None


def scopes(args):
    result = set()
    for arg in args:
        short = re.fullmatch(r"-([gpyql]+)(?:[as].*)?", arg)
        if arg == "--global" or (short and "g" in short[1]):
            result.add("global")
        if arg == "--project" or (short and "p" in short[1]):
            result.add("project")
    return result


def update_args(args):
    """Keep native update flags, extracting names and explicit scopes."""
    flags, names = [], []
    index = 0
    while index < len(args):
        arg = args[index]
        index += 1
        if arg == "--source":
            if index == len(args) or args[index].startswith("-"):
                raise ValueError("--source requires a skill source")
            flags.extend([arg, args[index]])
            index += 1
        elif arg in ("--global", "--project"):
            continue
        elif re.fullmatch(r"-[gpy]+", arg):
            if "y" in arg:
                flags.append("-y")
        elif arg == "--":
            flags.append("--")
            names.extend(args[index:])
            break
        elif arg.startswith("-"):
            flags.append(arg)
        else:
            names.append(arg)
    return flags, names


def add_source(args):
    """Find the CLI's first positional source, skipping option values and lists."""
    index = 0
    while index < len(args):
        arg = args[index]
        index += 1
        if arg == "--":
            return args[index] if index < len(args) else None
        if arg in ("--metadata", "--rename"):
            index += 1
        elif (arg in ("--agent", "--skill", "--exclude", "--subagent")
              or re.fullmatch(r"-[gpyql]*[as]", arg)):
            while index < len(args) and not args[index].startswith("-"):
                index += 1
        elif arg and not arg.startswith("-"):
            return arg
    return None


def approved_add(name, source):
    # The CLI resolves shorthand against GH_HOST, which can be a private server.
    repo = re.escape(MANAGED_SOURCES[name][0])
    source = (source or "").lower()
    if source.startswith("https://github.com/"):
        return bool(re.fullmatch(rf"https://github\.com/{repo}(?:\.git)?/?", source))
    return (os.environ.get("GH_HOST", "").strip().lower() in ("", "github.com") and
            bool(re.fullmatch(rf"(?:github:)?{repo}(?:\.git)?/?(?:@{re.escape(name)})?", source)))


def has_project_skills():
    cwd = Path.cwd()
    if project_targets_shared():
        return False
    return (cwd / "skills-lock.json").is_file() or any(
        (folder / "SKILL.md").is_file()
        for folder in (cwd / ".agents/skills").glob("*")
    )


def project_targets_shared():
    return (Path.cwd() / ".agents/skills").resolve() == (ROOT / "agents/skills").resolve()


def run(command):
    return subprocess.run(command, check=False).returncode


def guarded(real, args, package):
    prefix = [real, *args[:package + 2]]
    operation = args[package + 1]
    rest = args[package + 2:]
    if "--help" in rest or "-h" in rest:
        return run([real, *args])
    end = rest.index("--") if "--" in rest else len(rest)
    options = rest[:end]
    requested_scopes = scopes(options)
    if requested_scopes == {"project"}:
        if project_targets_shared() and operation in ("update", "upgrade", "add", "a", "install", "i"):
            raise ValueError("project scope resolves to the managed global skill tree; use --global")
        return run([real, *args])
    is_update = operation in ("update", "upgrade")
    source = add_source(rest) if not is_update else None
    is_add = operation in ("add", "a") or (
        operation in ("install", "i") and ("global" in requested_scopes or source is not None)
    )
    if not is_update and not is_add:
        return run([real, *args])
    if is_add and ("--list" in options or "-l" in options):
        return run([real, *args])

    if is_update:
        flags, names = update_args(rest)
        if not requested_scopes:
            if has_project_skills():
                requested_scopes = {"project", "global"} if names else {"project"}
            else:
                requested_scopes = {"global"}
        if "project" in requested_scopes and project_targets_shared():
            raise ValueError("project scope resolves to the managed global skill tree; use --global")
        if requested_scopes == {"project"}:
            return run([*prefix, "--project", *flags, *names])

    lock = json.loads((ROOT / "agents/.skill-lock.json").read_text(encoding="utf-8"))["skills"]
    holds = load_holds(ROOT, lock)
    managed = [name for name in MANAGED_SOURCES
               if name in lock or (ROOT / "agents/skills" / name).exists()]
    for name in managed:
        validate_resource_source(name, lock.get(name))
    if HALLMARK in managed:
        sync_hallmark(ROOT, lock[HALLMARK], check=True)
    cached = None
    if VERCEL in managed:
        sync_resources(ROOT, lock, VERCEL, check=True)
        cached = (ROOT / "agents/skills" / VERCEL / "metadata.json").read_bytes()
    held_names = {slugify(name) for name in holds}
    for name, reason in holds.items():
        print(f"HOLD: {name}: {reason}", flush=True)

    if is_update:
        candidates = names or list(lock)
        local_names = {slugify(name) for name, entry in lock.items()
                       if entry.get("sourceType") == "local"}
        for name in candidates:
            if slugify(name) in local_names:
                print(f"LOCAL: {name}: maintained in the dotfiles repository", flush=True)
        skipped_names = held_names | local_names
        selected = [name for name in candidates if slugify(name) not in skipped_names]
        # The upstream CLI treats an empty selector list as update ALL.
        status = run([*prefix, "--global", *flags, *selected]) if selected else 0
    else:
        for index, arg in enumerate(options):
            renamed = options[index + 1] if arg == "--rename" and index + 1 < len(options) else (
                arg.split("=", 1)[1] if arg.startswith("--rename=") else ""
            )
            if slugify(renamed) in held_names:
                raise ValueError(f"Cannot install under held skill name {renamed!r}")
            if slugify(renamed) in managed:
                raise ValueError(f"Cannot rename a skill to the managed {slugify(renamed)} name")
        # Exclude both lock keys and installed slugs before the installer can
        # replace anything, including wildcard and --all selections.
        exclusions = set(holds) | held_names
        exclusions.update(name for name in managed if not approved_add(name, source))
        if exclusions:
            rest[end:end] = ["--exclude", *sorted(exclusions)]
        status = run([*prefix, *rest])

    # A future installer regression must not be silently accepted by the next
    # backup, even if the underlying process reported a successful update.
    current = json.loads((ROOT / "agents/.skill-lock.json").read_bytes())["skills"]
    load_holds(ROOT, current)
    if VERCEL in current or VERCEL in managed:
        sync_resources(ROOT, current, VERCEL, check=False, cached=cached, failed=bool(status))
    if not status and ("shadcn" in current or "shadcn" in lock):
        sync_resources(ROOT, current, "shadcn", check=current.get("shadcn") == lock.get("shadcn"))
    if not status and (HALLMARK in current or HALLMARK in managed):
        sync_hallmark(ROOT, current.get(HALLMARK), check=False)

    # A separate project failure must not leave a successful global refresh stale.
    if is_update and "project" in requested_scopes:
        project_status = run([*prefix, "--project", *flags, *names])
        load_holds(ROOT)
        return status or project_status
    return status


def main():
    real, *args = sys.argv[1:]
    try:
        package = package_index(args)
        if package is None or package + 1 == len(args):
            return run([real, *args])
        return guarded(real, args, package)
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"Skill update refused: {error}", file=sys.stderr)
        print("Review config/skills-refresh-holds.json and the approved skill snapshots.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
