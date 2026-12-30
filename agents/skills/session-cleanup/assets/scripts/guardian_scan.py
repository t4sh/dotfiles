"""Read-only Codex Guardian inventory. Print aggregate results only."""
import hashlib
import json
import os
import sqlite3
import stat
import sys
from contextlib import closing
from pathlib import Path
from uuid import UUID

GUARDIAN = {"subagent": {"other": "guardian"}}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def thread_id(value):
    require(isinstance(value, str) and str(UUID(value)) == value, "invalid thread ID")
    return value


def identity(path):
    info = path.lstat()
    require(path.resolve(strict=True) == path and stat.S_ISREG(info.st_mode)
            and info.st_uid == os.getuid() and info.st_nlink == 1, "unsafe file")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_blocks * 512


def header(path):
    reader = open
    if path.suffix == ".zst":
        from compression import zstd
        reader = zstd.open
    with reader(path, "rb") as stream:
        line = stream.readline(16 * 1024 * 1024)
    require(line.endswith(b"\n"), "incomplete or oversized header")
    event = json.loads(line)
    require(event["type"] == "session_meta", "unexpected rollout header")
    return event["payload"]


def inventory(root, current):
    root = root.resolve(strict=True)
    database = root / "state_5.sqlite"
    require(list(root.glob("state_*.sqlite")) == [database], "unknown state layout")
    identity(database)
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        rows = {key: (Path(path), archived, source) for key, path, archived, source
                in db.execute("SELECT id, rollout_path, archived, source FROM threads")}
        protected = {thread_id(current)}
        require(current in rows, "current thread missing")
        for edge in db.execute("SELECT parent_thread_id, child_thread_id FROM thread_spawn_edges"):
            protected.update(edge)

        reserved_parents = protected.copy()
        seen = set()
        candidates = {}
        for archived, folder in enumerate(("sessions", "archived_sessions")):
            directory = root / folder
            require(directory.is_dir() and not directory.is_symlink(), "unsafe rollout root")
            for base, dirs, files in directory.walk(on_error=raise_error):
                require(all(not (base / name).is_symlink() for name in dirs + files), "linked entry")
                for name in files:
                    if ".jsonl" not in name and not name.startswith("rollout-"):
                        continue
                    require(name.endswith((".jsonl", ".jsonl.zst")), "unknown rollout format")
                    path = base / name
                    signature = identity(path)
                    meta = header(path)
                    key = thread_id(meta["id"])
                    require(key not in seen and key in rows, "duplicate or unindexed rollout")
                    seen.add(key)
                    expected, flag, source = rows[key]
                    require(flag == archived and name.endswith((key + ".jsonl", key + ".jsonl.zst"))
                            and path in (expected, Path(str(expected) + ".zst")), "rollout mismatch")
                    parent = meta.get("parent_thread_id")
                    fork = meta.get("forked_from_id")
                    for link in (parent, fork):
                        if link is not None:
                            protected.add(thread_id(link))
                    if key == current or fork is not None or meta["source"] != GUARDIAN:
                        reserved_parents.update((parent, fork))
                    if meta["source"] == GUARDIAN:
                        require(json.loads(source) == GUARDIAN and parent, "ambiguous Guardian")
                        if archived:
                            reserved_parents.add(parent)
                        elif fork is None and parent not in rows:
                            candidates[key] = (parent, str(path), signature)
        require(seen == rows.keys(), "incomplete rollout coverage")
        return {key: value for key, value in candidates.items()
                if key not in protected and value[0] not in reserved_parents}


def raise_error(error):
    raise error


def main():
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    try:
        found = inventory(home, os.environ["CODEX_THREAD_ID"])
    except Exception as error:
        # Parser errors may include private metadata.
        sys.exit(f"Guardian scan unresolved ({type(error).__name__}). Check runtime, "
                 "current ID, schema and rollout coverage. Preserve conversations.")
    print(json.dumps({
        "candidates": len(found),
        "missing_parents": len({row[0] for row in found.values()}),
        "allocated_bytes": sum(row[2][-1] for row in found.values()),
        "snapshot_sha256": hashlib.sha256(json.dumps(found, sort_keys=True).encode()).hexdigest(),
    }))


if __name__ == "__main__":
    main()
