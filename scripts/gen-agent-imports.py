#!/usr/bin/env python3
"""Generate the Codex startup imports from the canonical rulebook index."""
import argparse
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
BEGIN = "<!-- BEGIN generated always-on imports -->"
END = "<!-- END generated always-on imports -->"


def regular_file(path):
    if path.resolve() != path or not path.is_file():
        raise ValueError(f"expected a regular checkout file: {path}")
    return path


def always_on_rules(root):
    index = regular_file(root / "agents/AGENTS.md").read_text(encoding="utf-8")
    sections = re.findall(r"^## Always on\s*\n(.*?)(?=^## |\Z)", index, re.M | re.S)
    if len(sections) != 1:
        raise ValueError("index must contain exactly one Always on section")
    contents = {}
    for line in sections[0].splitlines():
        if not line.strip():
            continue
        link = re.fullmatch(r"- \[[^\]]+\]\(\./rules/([A-Za-z0-9._-]+\.md)\)", line.strip())
        if not link or link[1] in contents:
            raise ValueError(f"invalid or duplicate always-on entry: {line}")
        rule = link[1]
        body = regular_file(root / "agents/rules" / rule).read_text(encoding="utf-8")
        if not re.search(r"^Always on\.", body, re.M) or BEGIN in body or END in body:
            raise ValueError(f"invalid always-on rule: {rule}")
        contents[rule] = body
    if not contents:
        raise ValueError("empty Always on section")
    return contents


def replace_imports(text, imports):
    if text.count(BEGIN) != 1 or text.count(END) != 1 or text.index(BEGIN) > text.index(END):
        raise ValueError("Codex bridge must contain exactly one ordered generated import block")
    before, _, tail = text.partition(BEGIN)
    _, _, after = tail.partition(END)
    return before + BEGIN + "\n" + imports + "\n" + END + after


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="report drift without writing")
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args()
    try:
        root = args.root.resolve()
        target = regular_file(root / "config/codex/AGENTS.md")
        rules = always_on_rules(root)
        imports = "\n".join(f"## Source: ~/.agents/rules/{name}\n\n{body}" for name, body in rules.items())
        text = target.read_bytes().decode("utf-8")
        expected = replace_imports(text, imports)
        if text != expected:
            if args.check:
                raise ValueError("Codex imports drifted; run make agent-clients-generate")
            target.write_bytes(expected.encode("utf-8"))
    except (OSError, ValueError) as exc:
        print(f"agent imports: {exc}", file=sys.stderr)
        return 1
    print("Codex imports match the canonical rulebook")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
