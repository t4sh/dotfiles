"""Filter Windows project output rows using supplied evidence. No host or file operations."""
import argparse
import json
from pathlib import PureWindowsPath
import sys


def absolute_path(value):
    if not isinstance(value, str):
        raise ValueError("expected a resolved Windows path")
    path = PureWindowsPath(value)
    if not path.is_absolute() or ".." in path.parts or path.drive.startswith(("\\\\?", "\\\\.")):
        raise ValueError("unresolved or device path")
    if any(part.endswith((".", " ")) or ":" in part for part in path.parts[1:]):
        raise ValueError("ambiguous Windows name or alternate stream")
    return path


def review(inventory, *, recheck=False):
    """Keep overlapping rows without turning a served file's ancestors into serving roots."""
    if not recheck and ("offered" in inventory or "selected" in inventory):
        raise ValueError("selection data requires --recheck")
    roots = inventory["served_roots"]
    rows = inventory["rows"]
    if not isinstance(roots, list) or not isinstance(rows, list):
        raise ValueError("expected lists of served roots and rows")
    served = {absolute_path(root) for root in roots}
    protected = served.copy()
    paths = {}
    keep = {}
    for row in rows:
        key = row["id"]
        if not isinstance(key, str) or not key.strip() or key in paths:
            raise ValueError("missing or duplicate row ID")
        path = absolute_path(row["path"])
        paths[key] = path
        if path == path.parent or row.get("unused") is not True:
            keep[key] = "In use or usage unverified"
        elif row.get("handles_clear") is not True:
            keep[key] = "Open users or incomplete handle coverage"
        if key not in keep:
            continue
        # A directory can be in use because it contains a live route. Keep
        # the directory as a unit without making it a new serving root.
        contains_preview = (
            path != path.parent
            and row.get("unused") is False
            and row.get("handles_clear") is True
            and any(path in root.parents for root in served)
        )
        if not contains_preview:
            protected.add(path)

    if recheck:
        offers = inventory["offered"]
        choices = inventory["selected"]
        if not isinstance(offers, dict) or not isinstance(choices, list):
            raise ValueError("expected original offers and selected IDs")
        if not all(isinstance(key, str) for key in choices):
            raise ValueError("invalid selection")
        selected = set(choices)

    eligible = []
    for key, path in paths.items():
        if key in keep:
            continue
        if any(path.is_relative_to(root) or root.is_relative_to(path) for root in protected):
            keep[key] = "Overlaps a served or protected path"
        elif recheck and (key not in selected or key not in offers or absolute_path(offers[key]) != path):
            keep[key] = "No matching original offer and selection"
        else:
            eligible.append(key)
    return {"keep": keep, "eligible": eligible}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--recheck", action="store_true", help="require the original offers and selected IDs")
    args = parser.parse_args()
    try:
        print(json.dumps(review(json.load(sys.stdin), recheck=args.recheck)))
    except (KeyError, TypeError, ValueError) as error:
        sys.exit(f"Keep all project rows: invalid inventory ({error})")
