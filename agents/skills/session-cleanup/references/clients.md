# Client differences

Read the row for the client running this session. An agent hosted inside an editor follows its own row: Claude Code or Codex in VS Code or Zed keeps its own permissions, sandbox and history. Locations are macOS defaults. Checked December 16, 2026. Reviewed VS Code Copilot and OpenCode again on December 30, 2026. Recheck behavior that matters if the client is newer.

| Client | What limits commands | Effect on this skill | Client-owned state |
|---|---|---|---|
| Codex | `workspace-write` sandbox. A reviewer model can approve escalation instead of the user | `ps`, `top` and `kill` are denied, even `kill -0`. `lsof` and Git reads work. On macOS, find processes with `lsof`, then request host access to measure or stop them | `~/.codex` sessions, archives and databases. See [Codex storage maintenance](#codex-storage-maintenance) for the narrow selectable maintenance actions. Codex removes its own worktrees in `~/.codex/worktrees` |
| Claude Code | Permission mode. The sandbox is optional, and writes the working folders and `$TMPDIR` | `CLAUDE_CODE_SESSION_ID` names the record. Bypass modes do not prompt | `~/.claude/projects`, which expires under `cleanupPeriodDays`, and `~/Library/Application Support/Claude` |
| VS Code Copilot | Approval rules. The agent sandbox is off by default | Checkpoints cannot undo a terminal deletion. Keep agent worktrees. **Chat: Open Worktree Cleanup** can commit untracked files and delete ignored files when it removes a worktree | `~/.copilot` and `~/Library/Application Support/Code` |
| Zed Agent | Terminal commands ask by default. The sandbox writes the project and a per-thread `$TMPDIR` | `/tmp` may be blocked. If so, keep the record in the conversation. Terminal tabs and external agents are outside the sandbox | `~/Library/Application Support/Zed`. `external_agents` there holds installed agents, not leftovers |
| OpenCode | The base policy allows shell commands and access outside the project. It asks before reading most `.env` files. **Allow always** can save a command prefix for the project | Require the user's reply to the table even if the command runs without a prompt. Choose **Allow once** when prompted for an approved action. | `~/.local/share/opencode`, including undo snapshots. One background service can serve several sessions, so never stop it |

For any other client, assume no safeguards and treat its data folder and parent processes as client state.

## Native Windows

Use PowerShell 7 with host access for process and listener checks. The table above describes observed Mac defaults, not Windows paths or permissions. Identify the running client's actual Windows data root from its configuration and report its measured size or the failed measurement; use that client's own controls. Codex database, cache and Guardian maintenance below remains Mac-only.

- **Processes are report-only.** In both modes, leave all workers, children, watchers, proxies and preview servers running. Never offer or execute Stop, including automatic preview shutdown during `curtain-down`. A verified launch, an explicit selection or a request to force termination cannot change this. Do not signal a process, send a shutdown request or stop a task through its launcher.
- **Disk selection:** keep files that a running task serves, writes or holds open, even after approval. Never move, rename or delete a path to make its process exit. Apply only independently selected and revalidated files. Windows project outputs never enter the Mac Codex storage procedure.
- **Inventory:** use `Get-CimInstance Win32_Process` for PID, parent and creation time. CIM has no working-directory field. Attribute a task only when its retained launch handle, PID and creation time match independent project and launch evidence. Mark missing evidence or denied access unknown. Omit arguments and environment values. Label `Get-Process` memory as working-set bytes. Match `Get-NetTCPConnection -State Listen` by owning PID and exact backend address and port. Report blockers separately from selectable files and exclude process memory from savings.
- **Paths and open users:** resolve junctions and symlinks in every path component against the resolved checkout before inventory and again before application; `Resolve-Path` alone does not establish containment. Keep escaped or retargeted paths. A failed exclusive file-open probe can establish that a file is busy, but a successful probe does not prove there are no readers or writers in a directory. Use an available handle inventory with host access; without that check, keep dependent rows. Do not install a handle tool or close another application's handle just to clear the check.
- **Session records:** use the expanded `%LOCALAPPDATA%\agent-sessions` path. Before creating or appending, reject reparse points in the folder, its ancestors and the record. Verify the actual directory/file owner SID matches the current user's SID and the DACL grants no other principal access. Create new directories with protected, user-only inheritable ACLs, then verify the effective ACL and owner. Do not tighten an existing folder's ACL or replace an unknown file. A new record must be created exclusively; an append must recheck the same owned regular file. Use UTF-8 and literal paths, including spaces and non-ASCII names. A failed or unavailable check means keep the record in the conversation.

The author-only `assets/evals/windows-native.ps1` fixture checks its own PowerShell host and loopback listener, plus disposable file and record safeguards. It never accesses client stores or the live session-record folder. Disk selection, Trash and cross-volume preservation need separate behavioral checks.

### Windows disk review

Run [the disk guard](../assets/scripts/windows_disk_guard.py) from the skill
directory with `python -B assets/scripts/windows_disk_guard.py` (Python 3.10+).
Send JSON on stdin before making the table and immediately before each project
disk action. It filters your evidence without inspecting or changing the host.

1. Include every known serving root and individually served path in
   `served_roots`, even between requests. Use launch records, live listener
   ownership and the project's route configuration. Supply resolved absolute
   Windows paths with consistent volume names. Include blocked rows. A directory
   containing a served subtree stays **Keep** as a whole. Its independent
   children are separate candidates. Never drop the parent from inventory
   or add it to `served_roots` solely because a child is served.
2. Set `unused` true only after excluding active serving, watching, writing and
   other use. Set `handles_clear` true only with complete, permitted handle
   coverage. For a parent known to contain a live route, set `unused` false.
   If usage is unknown, omit `unused`. Missing or incomplete handle evidence
   means `handles_clear` is false. Keep dependent rows whenever checks are
   incomplete, including uncertain aliases.
3. Report `keep` IDs and reasons below the table. Only `eligible` IDs proceed
   to the usual ownership and Git checks. Save a private `offered` map of
   eligible IDs to their exact resolved paths as actually offered.
4. Before each action add `--recheck`. Selection data without this flag fails
   closed. Supply fresh inventory plus the original
   `offered` map and `selected`, the list of disk IDs from the owner's reply.
   Check the chosen action and file identity separately. Use the result
   verbatim: **Keep** rows never enter an action table, command or savings
   estimate. If the helper is unavailable, fails or omits rows, keep those paths.

Example with synthetic paths:

```json
{
  "served_roots": ["C:/demo/dist"],
  "rows": [
    {"id": "A", "path": "C:/demo/dist/page.html", "unused": false, "handles_clear": true},
    {"id": "B", "path": "C:/demo/out", "unused": true, "handles_clear": true}
  ]
}
```

If the owner selects both, add `"offered": {"B": "C:/demo/out"}` and
`"selected": ["A", "B"]` to the fresh inventory. **Keep A** because the
preview still serves it. Only **B** can proceed. If B becomes served, keep both.
Windows project outputs never enter the Mac database workflow.

## Process actions on macOS and Linux only

### Preview shutdown

During `curtain-down` on macOS and Linux, stop each verified localhost preview server this session launched, including an app behind a named Portless route. Honor explicit keep requests. Match this session's launch evidence to the live process or task handle and its backend listener. A URL, route name, port or matching project directory alone cannot establish ownership. Keep and report any preview with uncertain identity or another active owner.

Immediately recheck identity and listener, then use the [selected process shutdown procedure](#selected-process-shutdown). For Portless, target only the preview's own process and workers. Leave the shared proxy and other routes running and verify the backend listener independently of the proxy listener. Report stopped previews separately from selectable rows and report any failed or unverified stop. During `clean-slate`, all process stops require selection.

### Selected process shutdown

On macOS use the [version-checked stop](#macos-process-identity). On Linux send a normal termination signal to the task's own process or handle. On these two platforms, recheck each surviving worker against its own launch evidence and use the same platform procedure. A changed identity means Keep, even after selection. Confirm that all of them and the listener are gone with the check that found them. "Operation not permitted" does not mean a process is gone. Ask before a forced kill. Leave shared proxies and other routes running.

## macOS process identity

For a PID-based stop, use the [Mac helper](../assets/scripts/macos-process.c)
on the host. From the skill folder, build once per session in a fresh private
directory with Apple Command Line Tools. Keep the path private.

```sh
guard_dir="$(mktemp -d)" || exit 1
/usr/bin/cc assets/scripts/macos-process.c -lbsm -o "$guard_dir/guard" || exit 1
```

1. **Launch.** While the task still owns the child, run `"$guard_dir/guard" record "$pid"`.
   Save the single output field alongside its launch evidence. It binds the boot,
   PID, precise kernel start time and execution version. Capture each worker
   separately. Never generate a missing launch receipt during review.
2. **Review.** Run `"$guard_dir/guard" check "$pid" "$receipt"` with that exact
   launch value. Offer Stop only on exit 0 and independent proof of ownership,
   use and scope. A reused PID, an executable replacement or a legacy record
   with only `ps` output means Keep. A match alone grants no permission.
3. **Stop.** After selection or an authorized default preview stop, recheck
   use and listener ownership and run `"$guard_dir/guard" stop "$pid" "$receipt"`.
   The helper repeats the comparison and sends only TERM through the live
   audit token. The kernel checks the execution version at delivery. Verify
   exit separately. If the PID belongs to a replacement, leave it running
   and keep any files it uses.

Treat missing tools, unavailable identity, access errors and any nonzero exit
as Keep. Never retry with a numeric PID signal, a process group or a name.
Apply the same rule to surviving workers. A retained task handle that targets
only the original execution can substitute for the helper.

## Codex storage maintenance

Run this check on local macOS during Codex `curtain-down` or a direct Codex disk-cleanup request. On other operating systems, or when the local store cannot be identified, report its size and use the client's own conversation/archive controls. Database compaction and stale-file cleanup were exercised on macOS on December 19, 2026. Requires SQLite (or Python 3 with `sqlite3`), filesystem metadata, and host access for selected writes outside the sandbox.

### Inventory and selection

1. Resolve the local Codex data root (`CODEX_HOME` if configured, otherwise `~/.codex`). Measure that directory, available volume space, and the `sessions`, `archived_sessions`, `tmp`, `.tmp`, `cache` and database sizes. Measure `~/Library/Logs/com.openai.codex`, `~/Library/Caches/Codex`, `~/Library/Caches/com.openai.codex` and `~/Library/Application Support/Codex` when present. Inspect the immediate contents of both Codex temp folders and Codex-named entries under `/private/tmp` and `$TMPDIR` for size and ownership. Preserve current runtime scratch, plugin/marketplace checkouts, lock files, generated images, attachments, settings and authentication files. Use the general session record procedure for attributable project scratch outside the store.
2. For the initial comparison read only thread IDs, rollout paths and archive flags from the installed state database (`state_5.sqlite` in the verified layout). Compare the session and archive rollout files with those records by exact path or UUID, including compressed `.jsonl.zst` variants of `.jsonl` paths. Report matched and unmatched counts per directory. A missing record or a path mismatch alone cannot prove intentional deletion. Always run the [Guardian check](#orphaned-guardian-conversations) next. Preserve other rollouts and use the Codex app’s controls for ordinary conversation deletion. Report an unreadable or changed schema as unresolved.
3. For the six known local databases below, open each existing regular, non-symlink file inside the resolved root read-only (`mode=ro` or `sqlite3 -readonly`) and obtain `PRAGMA page_size`, `page_count`, `freelist_count`, `auto_vacuum`, `journal_mode` and `quick_check`. Record file identity and allocated size. Estimate reclaimable disk as `freelist_count * page_size`, rather than the database's total size. Add a **Compact** row for each healthy supported database with unused pages. Preserve databases with failed or unavailable checks, unrecognized filenames, or unsupported modes.

   | Database in Codex data root | Supported compaction |
   |---|---|
   | `thread_history_1.sqlite`, `state_5.sqlite`, `logs_2.sqlite` | Incremental (`auto_vacuum=2`) |
   | `queue_1.sqlite`, `turn_metadata_1.sqlite` | Incremental (`auto_vacuum=2`) |
   | `.codex-global-state.sqlite` | Incremental if mode 2. Full `VACUUM` if mode 0 and its only application table is the `settings` table with primary key `(scope, key)` and `WITHOUT ROWID` |

4. Inventory only regular, non-symlink files within these allowlisted disposable locations. Resolve the actual containing paths and check open users. The age thresholds retain recent diagnostic/fallback data. Propose **Delete** for matching, unopened files and show allocated size and count by directory.

   | Location | Candidate files |
   |---|---|
   | `cache/remote_plugin_catalog`, `cache/codex_app_directory`, `cache/codex_apps_tools`, `cache/bundled_plugin_exclusions`, `cache/codex_apps_server_info` under the Codex root | `*.json` with modification time older than 30 days |
   | `~/Library/Logs/com.openai.codex` | `codex-desktop-*.log` with modification time older than 7 days |

   Keep active/recent files, unrecognized caches, the remaining client state and any file whose ownership or open status is uncertain. Record each candidate's exact path and identity for the shared selection table. The same batch approval applies to this maintenance, including `curtain-down`.

### Orphaned Guardian conversations

On local macOS run `python3 -B assets/scripts/guardian_scan.py` from the skill directory with the actual Codex home and trusted current `CODEX_THREAD_ID`. Requires Python 3.12+ with SQLite and 3.14+ with `compression.zstd` for compressed files. If unavailable or the scan fails, report unresolved coverage and keep conversations. Continue independent checks. Never treat a partial scan as zero.

The helper opens state read-only and parses only the first session metadata event in each active and archived rollout. Keep metadata private. It cross-checks the exact Guardian source in both stores and requires a direct parent ID absent from both. Spawn edges alone miss Guardians. It excludes archived children, forks, referenced threads and the current session. A missing parent does not establish intent to delete.

- Report aggregate results including zero. For cleanup, use the helper’s `inventory(root, current)` mapping privately to check each candidate against live workers, open files and current-session relationships. Keep uncertain or active items. Save the exact eligible IDs, parents, paths, identities and digests privately for the selection. Recalculate totals for that subset. Never print transcript contents. A scan, a Compact selection or a stale-file selection grants no conversation deletion.
- Only for an explicitly selected Guardian row, repeat the full check immediately before acting. On changed membership, snapshot, file contents, open status or lost evidence, skip the group and rebuild the review. Never substitute new candidates. Use only a verified Codex conversation deletion operation scoped to those exact leaf IDs. If its effects cannot be bounded, keep the group. Never unlink rollouts independently or improvise database edits.
- Compare before and after against a private baseline. Verify selected files, thread rows, session index entries and associated history, log and turn records are gone where present. Confirm unrelated IDs and files remain, allowing verified live appends, and check the current session separately. Recheck database integrity and rescan. Report residuals or unexpected changes immediately and stop on discrepancies. Measure actual allocated space released separately from estimates and reusable SQLite pages. Compaction requires its own selection.

### Apply approved actions

- Recheck each selected database identity, supported mode, `quick_check`, free pages and volume space. Open the existing database for SQLite-managed writes (`mode=rw`), with a short busy timeout (about two seconds). Ensure headroom for temporary database/WAL growth. The live database may be open by Codex because SQLite coordinates these transactions with other connections.
- For incremental compaction, run `PRAGMA incremental_vacuum(20000)` in separate batches until no free pages remain or progress stops. Exhaust each result cursor when using Python `sqlite3` so the full batch executes. For WAL databases, checkpoint with `PRAGMA wal_checkpoint(PASSIVE)` between batches, then attempt `PRAGMA wal_checkpoint(TRUNCATE)` at the end. If SQLite reports busy, allow a brief retry and leave blocked pages for the next review. For the mode-0 settings database alone, use `VACUUM` with at least twice its file size available for SQLite's temporary work. Keep SQLite sidecar files under SQLite's control.
- Recheck every approved cache/log path against the recorded identity, age, containment, type and open-user check. Delete only the approved exact files. Skip changed, missing-user-check or newly opened files, and continue independent actions. Leave the directory structures in place.
- Reopen each compacted database read-only and run `PRAGMA quick_check` and measure its size and remaining free pages. If a check fails, stop further maintenance on that database, report the result and retain its files. Remeasure the store and recheck session/archive matches after selected actions. Report any busy checkpoint and actual main-file size reduction, avoiding double-counting estimated free pages or WAL allocations.

**Done when** the storage report includes before/after sizes and reclaimed bytes, each selected database's integrity result, the cache/log counts, the session/archive match counts or unresolved checks, and any kept or skipped items. If nothing qualifies or no selection was made, report the inventory alone.

Sources: [Codex sandboxing](https://learn.chatgpt.com/docs/sandboxing), [approvals](https://learn.chatgpt.com/docs/agent-approvals-security) and [worktrees](https://learn.chatgpt.com/docs/environments/git-worktrees); [Claude Code sandbox](https://code.claude.com/docs/en/sandbox-reference) and [permission modes](https://code.claude.com/docs/en/permission-modes); [VS Code sandboxing](https://code.visualstudio.com/docs/agents/run/agent-sandboxing), [checkpoints](https://code.visualstudio.com/docs/agents/guides/get-agent-back-on-track) and [worktrees](https://code.visualstudio.com/docs/agents/run/worktrees); [Zed sandboxing](https://zed.dev/docs/ai/sandboxing), [permissions](https://zed.dev/docs/ai/tool-permissions) and [external agents](https://zed.dev/docs/ai/external-agents); [OpenCode permissions](https://opencode.ai/docs/permissions/) and [snapshots](https://opencode.ai/docs/snapshots/). The Codex command limits were tested locally with Codex 0.177.4.
