#!/usr/bin/env python3
"""Capture and merge reviewed Elyx preferences without copying app state."""

import argparse
import json
import os
from pathlib import Path
import re
import sys
import tempfile


EDITOR_KEYS = ("showAllFiles", "openFilesInNewTab", "canvasAppearance",
               "canvasBackgrounds", "pixelGrid")
FILES = {"editor": "settings-api.json", "agent": "pi-agent-api.json"}
# Provider and model identifiers are preferences, while credentials and custom
# provider configurations belong to the application.
PROVIDERS = {"anthropic", "openai", "openai-codex", "google",
             "google-gemini-cli", "github-copilot", "xai", "groq", "mistral",
             "openrouter", "amazon-bedrock"}
THINKING_LEVELS = {"off", "minimal", "low", "medium", "high", "xhigh", "max"}


class UnreviewedAgentProvider(ValueError):
    pass


def read(path):
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError("preference paths must not be symlinks")
    if not path.is_file():
        raise ValueError("preferences must be regular files")
    data = json.loads(path.read_text())
    if not isinstance(data, dict):
        raise ValueError("preferences must be a JSON object")
    return data


def editor_settings(data):
    result = {}
    for key in EDITOR_KEYS:
        if key not in data:
            continue
        value = data[key]
        if key == "canvasAppearance":
            if value not in ("light", "dark", "app"):
                raise ValueError("invalid canvas appearance")
        elif key == "canvasBackgrounds":
            if not isinstance(value, dict) or any(
                canvas not in ("editor", "codePreview") or
                background not in ("none", "dots", "graph")
                for canvas, background in value.items()
            ):
                raise ValueError("invalid canvas backgrounds")
        elif type(value) is not bool:
            raise ValueError(f"{key} must be a boolean")
        result[key] = value
    return result


def agent_settings(data):
    config = data.get("newSessionConfig")
    if config is None:
        return {}
    if not isinstance(config, dict) or not isinstance(config.get("model"), dict):
        raise ValueError("invalid Elyx new-session model selection")
    model = config["model"]
    provider, model_id = model.get("provider"), model.get("modelId")
    if not isinstance(provider, str):
        raise ValueError("invalid Elyx model provider")
    if provider not in PROVIDERS:
        raise UnreviewedAgentProvider("unreviewed Elyx model provider")
    if not isinstance(model_id, str) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,120}", model_id
    ) or "://" in model_id or re.match(r"(sk-|ghp_|glpat-|eyJ)", model_id, re.I):
        raise ValueError("invalid Elyx model identifier")
    result = {"model": {"provider": provider, "modelId": model_id}}
    if "thinkingLevel" in config:
        level = config["thinkingLevel"]
        if level is not None and (not isinstance(level, str) or level not in THINKING_LEVELS):
            raise ValueError("invalid Elyx thinking level")
        result["thinkingLevel"] = level
    return {"newSessionConfig": result}


def write(path, data):
    if path.is_symlink() or path.parent.is_symlink():
        raise ValueError("preference paths must not be symlinks")
    content = json.dumps(data, sort_keys=True, indent=2) + "\n"
    if path.exists():
        if not path.is_file():
            raise ValueError("preferences must be regular files")
        if path.read_text() == content:
            return
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("capture", "restore", "check", "audit", "preflight"))
    parser.add_argument("--kind", choices=FILES, required=True)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--home", type=Path, default=Path.home())
    args = parser.parse_args()
    if args.kind == "agent" and os.environ.get("DOTFILES_PUBLIC_SNAPSHOT") == "1":
        raise ValueError("Elyx agent selection is private-only")
    select = editor_settings if args.kind == "editor" else agent_settings
    live = args.home / "Library/Application Support/Elyx" / FILES[args.kind]
    if args.action == "capture":
        if not live.exists() and not live.is_symlink():
            return 3
        try:
            value = select(read(live))
        except UnreviewedAgentProvider:
            return 4
        write(args.snapshot, value)
        return 0
    saved = read(args.snapshot)
    if saved != select(saved):
        raise ValueError("snapshot contains unreviewed Elyx preferences")
    if args.action == "audit":
        return 0
    if not live.exists() and not live.is_symlink():
        if args.action == "check":
            return 3
        current = {}
    else:
        current = read(live)
    if args.action in ("restore", "preflight"):
        if not live.parent.is_dir() or live.parent.is_symlink():
            raise ValueError("launch Elyx once before restoring preferences")
        if args.kind == "editor":
            for key in EDITOR_KEYS:
                current.pop(key, None)
            current.update(saved)
        else:
            if "newSessionConfig" in saved:
                # Merge the known selections while preserving newer app-owned
                # fields in the same store.
                config = current.get("newSessionConfig") or {}
                if not isinstance(config, dict):
                    raise ValueError("invalid live Elyx new-session configuration")
                desired = saved["newSessionConfig"]
                config.pop("thinkingLevel", None)
                config.update(desired)
                current["newSessionConfig"] = config
            else:
                current.pop("newSessionConfig", None)
        if select(current) != saved:
            raise ValueError("Elyx preferences cannot be merged")
        if args.action == "preflight":
            return 0
        write(live, current)
        if select(read(live)) != saved:
            raise ValueError("Elyx preference read-back failed")
        return 0
    return 0 if select(current) == saved else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, TypeError) as error:
        # Never print raw JSON or provider configuration on a failed capture.
        if isinstance(error, json.JSONDecodeError):
            error = ValueError("invalid preference JSON")
        print(f"Elyx preferences: {error}", file=sys.stderr)
        sys.exit(2)
