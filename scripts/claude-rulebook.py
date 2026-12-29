#!/usr/bin/env python3
"""Claude Code load checkpoint; applicability remains owned by the rulebook/model.

Mac adapter. Session state contains paths/hashes, never prompts or tool contents.
"""
import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import uuid

try:
    import fcntl
except ImportError:
    fcntl = None

SCRIPT = Path(__file__).resolve()
EVENTS = ("SessionStart", "UserPromptSubmit", "InstructionsLoaded", "PreToolUse", "PostToolUse",
          "PostToolBatch", "Stop")
ACTION_REFERENCE_DIRS = ("attribution", "lifecycle")
SHELL_OPERATORS = "`$;&|<>\n\r"
# Homebrew removes old Python versions; the gate blocks every tool when its interpreter is missing.
MAC_PYTHON = "/usr/bin/python3"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def current(path):
    """Digest of a readable file; None when it cannot be read, and so can never be evidence."""
    try:
        return digest(path)
    except OSError:
        return None


def confirmation(state_dir, session_id):
    """The session's selection status file. Reading it is the command-free acknowledgement step."""
    return state_dir / (hashlib.sha256(session_id.encode()).hexdigest() + ".selection.md")


def confirms(state_dir, session_id, value):
    """Whether a Read input names this session's selection status file."""
    try:
        return Path(value).expanduser().resolve() == confirmation(state_dir, session_id).resolve()
    except (TypeError, ValueError, AttributeError, RuntimeError):  # RuntimeError: "~unknown-user/..."
        return False


def inventory(root):
    index = root / "AGENTS.md"
    groups = {}
    for heading, body in re.findall(r"^## ([^\n]+)\n(.*?)(?=^## |\Z)", index.read_text(), re.M | re.S):
        for name in re.findall(r"\(\./rules/([^/)]+\.md)\)", body):
            if name in groups:
                raise ValueError("duplicate indexed rule")
            groups[name] = heading
    disk = {p.name for p in (root / "rules").glob("*.md") if p.is_file()}
    if not groups or disk != set(groups):
        raise ValueError("canonical rule inventory differs from index")
    always = ["rules/" + n for n, h in groups.items() if h == "Always on"]
    if not always or any(not (h == "Always on" or h.startswith(("Activate", "Action-gated"))) for h in groups.values()):
        raise ValueError("unclassified canonical rule")
    return groups, ["AGENTS.md", *always]


def write(path, data):
    content = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    if path.exists() and path.read_text() == content:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as f:
            temporary = Path(f.name)
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


@contextlib.contextmanager
def session(args, session_id):
    if fcntl is None:
        raise ValueError("this hook adapter requires POSIX file locking")
    if not isinstance(session_id, str) or not session_id:
        raise ValueError("missing session identity")
    args.state_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    name = hashlib.sha256(session_id.encode()).hexdigest()
    path = args.state_dir / (name + ".json")
    with (args.state_dir / (name + ".lock")).open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = json.loads(path.read_text()) if path.exists() else {}
        if not isinstance(data, dict):
            raise ValueError("invalid checkpoint state; start a fresh session")
        try:
            yield data
        finally:
            write(path, data)


def spelled(root, name):
    """The on-disk spelling of a path under root, when another spelling reaches the same entry.

    A case-insensitive or normalising volume resolves several spellings to one file, while the
    index, the always-on list and the action gates match names exactly.
    """
    current, parts = root, []
    for part in Path(name).parts:
        try:
            entries = os.listdir(current)
        except OSError:
            entries = []
        if part not in entries:
            fold = unicodedata.normalize("NFC", part).casefold()
            same = [entry for entry in entries if unicodedata.normalize("NFC", entry).casefold() == fold]
            if len(same) == 1:
                part = same[0]
        parts.append(part)
        current = current / part
    return str(Path(*parts)) if parts else name


def relative(root, value):
    try:
        return spelled(root, str(Path(value).expanduser().resolve().relative_to(root)))
    except (ValueError, TypeError, RuntimeError):  # RuntimeError: "~unknown-user/..."
        return None


def prefix(args, interpreter=None):
    return [interpreter or sys.executable, str(SCRIPT), "--rulebook", str(args.rulebook), "--state-dir", str(args.state_dir)]


def guidance(args, session_id):
    return (
        "Rulebook checkpoint is closed. Before answering or using any other tool, invoke init-rulebook, "
        "or read its full loader at " + str(args.rulebook / "skills/init-rulebook/SKILL.md")
        + " if the skill is unavailable. Read the canonical index at " + str(args.rulebook / "AGENTS.md")
        + "; this hook validates the rules inventory against it (Glob path=" + str(args.rulebook / "rules")
        + " pattern=*.md is admitted). Use the index to choose only currently applicable rules and necessary "
        "references, and Read each one completely in a single whole-file Read before project access. Those "
        "reads select the rules for this prompt. Native always-on imports count when observed; action gates "
        "remain just-in-time. Run no command for the checkpoint. When every read you requested has returned, "
        "or when no further rule applies, confirm the selection: Read "
        + str(confirmation(args.state_dir, session_id)) + " in a tool batch of its own, as your last "
        "startup call. It reports what is confirmed or still pending. After it returns, continue with the "
        "request as usual: the host hook validates this evidence and seals at your next tool call, which "
        "then proceeds (a skill, a project read, any tool). Any other call before that is refused; reissue "
        "it afterwards. Load and confirm before answering as well, even when the answer needs no other "
        "tool. Nothing else runs while evidence is incomplete."
    )


def required(root, selected, groups, base):
    if not isinstance(selected, list) or not all(isinstance(n, str) for n in selected):
        raise ValueError("declare selected paths with complete --rules")
    for name in selected:
        path = root / name
        if (not name.startswith("rules/") or path.suffix != ".md" or relative(root, path) != name
                or any(part.startswith(".") for part in Path(name).parts) or not path.is_file()):
            raise ValueError("selected rule/reference must stay in canonical rules")
        top = Path(name).parts[1]
        if groups.get(top, "").startswith("Action-gated") or top in ACTION_REFERENCE_DIRS:
            raise ValueError("action gates cannot be preloaded by the startup checkpoint")
    return list(dict.fromkeys([*base, *selected]))


def selectable(root, groups, name):
    """A startup-eligible rule or reference: canonical visible Markdown outside every action gate."""
    try:
        required(root, [name], groups, [])
    except ValueError:
        return False
    return True


def pending(args, data, groups, base):
    if not data.get("started") or data.get("root") != str(args.rulebook):
        return ["fresh SessionStart initialization"]
    selected = data.get("selected")
    if not isinstance(selected, list) or not all(isinstance(n, str) for n in selected):
        raise ValueError("declare selected paths with complete --rules")
    missing = []
    loader = current(args.rulebook / "skills/init-rulebook/SKILL.md")
    if loader is None or data.get("loader") != loader:
        missing.append("init-rulebook")
    for name in dict.fromkeys([*base, *selected]):
        # A selected path that is no longer a readable canonical rule stays pending by name: only its
        # complete current contents are delivery, and a missing or unreadable file has none.
        value = current(args.rulebook / name) if name in base or selectable(args.rulebook, groups, name) else None
        if value is None or value not in (data.get("reads", {}).get(name), data.get("native", {}).get(name)):
            missing.append(name)
    return missing


def is_completion(args, command, session_id, generation):
    # Only this literal control command may run before the checkpoint. Never
    # accept command substitution, redirection, pipelines or a shell suffix.
    if not isinstance(command, str) or any(c in command for c in SHELL_OPERATORS):
        return False
    try:
        words = shlex.split(command)
        expected = [*prefix(args), "complete", "--session", session_id,
                    "--generation", generation, "--rules"]
        return words[:len(expected)] == expected and all(not w.startswith("-") for w in words[len(expected):])
    except ValueError:
        return False


def full_read(args, event):
    response = event.get("tool_response", {})
    file = response.get("file", {}) if isinstance(response, dict) else {}
    name = relative(args.rulebook, event.get("tool_input", {}).get("file_path"))
    if (not name or not isinstance(file, dict) or file.get("startLine") != 1
            or type(file.get("totalLines")) is not int or file["totalLines"] < 1
            or file.get("numLines") != file["totalLines"]):
        return None
    path = args.rulebook / name
    if not path.is_file() or not isinstance(file.get("content"), str):
        return None
    try:
        # Read strips the final newline; compare the actual returned text, not just
        # its requested limit or a successful tool status.
        if file["content"].rstrip("\n") != path.read_text().rstrip("\n"):
            return None
        return name, digest(path)
    except OSError:
        return None


def reopen(data, generation):
    """Bind a new prompt/context: nothing is selected, requested, confirmed, sealed or in flight for it yet."""
    data.update(selected=None, requested=[], sealed=False, loading=False, confirmed=None, confirming=None,
                answered=False, generation=generation, inflight={})


def status(data, missing, late):
    """Text of the selection status file: paths and state only, never prompt or rule contents."""
    selected = ", ".join(data.get("selected") or []) or "none"
    if missing:
        lines = ["Rulebook selection for this request: not confirmed.",
                 "Still pending: " + ", ".join(missing) + ".",
                 "Read each pending item completely. Then read this file again in a later tool batch, by itself."]
    elif late:
        lines = ["Rulebook selection for this request: not confirmed.",
                 "This read shared a tool batch with startup calls whose results you had not seen.",
                 "Read this file again in your next turn, in a tool batch of its own."]
    else:
        lines = ["Rulebook selection for this request: confirmed.",
                 "Selected rules and references: " + selected + ".",
                 "Continue with the request; the checkpoint seals at your next tool call.",
                 "If another rule or reference applies after all, read it completely before any other call, "
                 "then read this file again."]
    return "\n".join(lines) + "\n"


def reset(data, root, source, native=None):
    data.clear()
    data.update(started=True, root=str(root), source=source, native=native or {}, reads={},
                accept_native=source == "startup")
    reopen(data, uuid.uuid4().hex)


def receipt(args, data, session_id, groups, base, **binding):
    """Certificate for a sealed checkpoint; raises when the selection is not fully evidenced paths."""
    needed = required(args.rulebook, data["selected"], groups, base)
    evidence = {name: {"sha256": digest(args.rulebook / name),
        "source": "Read" if data.get("reads", {}).get(name) == digest(args.rulebook / name) else "InstructionsLoaded"}
        for name in needed}
    return {"rulebook_ready": True, "rulebook": str(args.rulebook), "session": session_id,
        "python": str(Path(sys.executable).resolve()),
        "generation": data["generation"], "selected": data["selected"], "required": needed,
        "loader_sha256": digest(args.rulebook / "skills/init-rulebook/SKILL.md"), "evidence": evidence, **binding}


def system_prompt(event, prompt_id):
    """Use host transcript provenance, never the submitted message's wording.

    The message is not yet appended at UserPromptSubmit on some clients. Resolve
    again at the next main-agent tool/Stop, when delivery has been recorded.
    """
    path = event.get("transcript_path")
    if not prompt_id or not isinstance(path, str):
        return False
    try:
        with Path(path).open() as transcript:
            for line in transcript:
                entry = json.loads(line)
                if (entry.get("type") == "user" and entry.get("promptId") == prompt_id
                        and entry.get("promptSource") == "system"
                        and entry.get("turnOrigin") in ("peer", "task_notification")):
                    return True
    except (OSError, ValueError, AttributeError):
        pass
    return False


def stop_failure(event, message):
    if event.get("stop_hook_active"):
        return {"continue": False, "stopReason": message + " Project tools remain closed; repair the rulebook or hook setup."}
    return {"decision": "block", "reason": message}


def hook(args, event, report=lambda record: None):
    """Decide one host callback. `report` receives host-side evidence records, never model context."""
    if not isinstance(event, dict) or not isinstance(event.get("tool_input", {}), dict):
        raise ValueError("invalid hook payload")
    kind = event.get("hook_event_name")
    sid = event.get("session_id")
    # This adapter enforces the main session only. Child callbacks must neither
    # mutate parent proof nor receive a command that seals the parent's prompt.
    if event.get("agent_id"):
        if kind == "PreToolUse" and event.get("tool_name") == "Bash":
            command = event.get("tool_input", {}).get("command", "")
            # Match the adapter by file name, so relative, aliased or symlinked
            # invocations are refused as well as the absolute path.
            if isinstance(command, str) and SCRIPT.name in command and "complete" in command:
                return {"hookSpecificOutput": {"hookEventName": kind, "permissionDecision": "deny",
                    "permissionDecisionReason": "The main-agent checkpoint cannot be completed by a subagent."}}
        return {}
    with session(args, sid) as data:
        if kind == "SessionStart":
            # Native imports may be observed before the first SessionStart.
            native = (data.get("native", {}) if not data.get("started")
                      and event.get("source", "startup") == "startup" else {})
            reset(data, args.rulebook, event.get("source", "startup"), native)
            report({"rulebook_checkpoint": "open", "session": sid, "generation": data["generation"]})
        elif kind != "InstructionsLoaded" and (not data.get("started") or data.get("root") != str(args.rulebook)):
            # A failed/timed-out SessionStart is recoverable without /clear.
            # Do not certify old imports or reads in this recovery context.
            reset(data, args.rulebook, "recovery")
            report({"rulebook_checkpoint": "open", "session": sid, "generation": data["generation"]})
        if kind in ("PreToolUse", "Stop") and data.get("submitted_prompt"):
            submitted = data.pop("submitted_prompt")
            if not system_prompt(event, submitted["id"]):
                reopen(data, submitted["generation"])
            else:
                # The submit hook already announced this token. Adopt it without
                # reopening selection, so a reseal with it is not refused as stale.
                old = data.get("generation")
                data["inflight"] = {tool_id: submitted["generation"]
                                    for tool_id, owner in data.get("inflight", {}).items() if owner == old}
                data["generation"] = submitted["generation"]
        if kind == "UserPromptSubmit":
            prompt_id = event.get("prompt_id")
            if system_prompt(event, prompt_id):
                return {}
            generation = uuid.uuid4().hex
            if isinstance(prompt_id, str) and prompt_id:
                data["submitted_prompt"] = {"id": prompt_id, "generation": generation}
            else:
                reopen(data, generation)
            report({"rulebook_checkpoint": "open", "session": sid, "generation": generation})
            return {"hookSpecificOutput": {"hookEventName": kind, "additionalContext":
                "For a new user request, reselect applicable rules. System/peer reports do not open a new request. "
                + guidance(args, sid)}}
        if kind == "PostToolBatch":
            # Every result of the batch has reached the model: its next turn may close the selection.
            data["loading"] = False
            return {}
        try:
            groups, base = inventory(args.rulebook)
        except (OSError, ValueError):
            message = "Canonical inventory is invalid. Read and repair the canonical AGENTS.md index before project work."
            if kind == "Stop":
                return stop_failure(event, message)
            if kind == "PreToolUse":
                value = event.get("tool_input", {})
                if (event.get("tool_name") in ("Read", "Edit", "Write")
                        and relative(args.rulebook, value.get("file_path")) == "AGENTS.md"):
                    return {}
                return {"hookSpecificOutput": {"hookEventName": kind, "permissionDecision": "deny", "permissionDecisionReason": message}}
            return {"hookSpecificOutput": {"hookEventName": kind, "additionalContext": message}} if kind == "SessionStart" else {}
        if kind == "SessionStart":
            return {"hookSpecificOutput": {"hookEventName": kind, "additionalContext": guidance(args, sid)}}
        if kind == "InstructionsLoaded":
            name = relative(args.rulebook, event.get("file_path"))
            if name in base and (not data.get("started") or data.get("accept_native")):
                value = current(args.rulebook / name)
                if value:
                    data.setdefault("native", {})[name] = value
            return {}
        if kind == "PostToolUse":
            observed = data.get("inflight", {}).pop(event.get("tool_use_id"), None)
            if observed is None or observed != data.get("generation"):
                return {}
            tool = event.get("tool_name")
            response = event.get("tool_response", {})
            if (tool == "Skill" and event.get("tool_input", {}).get("skill") == "init-rulebook"
                    and isinstance(response, dict) and response.get("success") is True
                    and response.get("commandName") == "init-rulebook"):
                data["loader"] = digest(args.rulebook / "skills/init-rulebook/SKILL.md")
            elif tool == "Read" and data.get("confirming") and event.get("tool_use_id") == data["confirming"]:
                # The acknowledgement returned. It takes effect once its tool batch has ended.
                data.update(confirmed=data["confirming"], confirming=None)
            elif tool == "Read":
                proof = full_read(args, event)
                if proof:
                    name, value = proof
                    if name == "skills/init-rulebook/SKILL.md":
                        data["loader"] = value
                    elif name == "AGENTS.md" or name.startswith("rules/"):
                        data.setdefault("reads", {})[name] = value
            return {}
        if not data.get("sealed"):
            # Until the seal, the selection is exactly the startup reads this prompt requested. A
            # requested path is never dropped: it stays pending until its contents are delivered.
            data["requested"] = list(data.get("requested") or [])
            data["selected"] = list(data["requested"])
        try:
            missing = pending(args, data, groups, base)
        except ValueError:
            missing = ["selection declaration"]
        ready = data.get("sealed") and not missing
        instructions = guidance(args, sid)

        def seal(confirmed=None, **trigger):
            # Host-side seal. It needs the evidence `complete` verifies, for this prompt's generation:
            # loader delivery, valid inventory, and complete current reads of the index, the always-on
            # rules and every rule this prompt requested. An attempted read is pending, never delivery.
            # At a tool call it also cites the confirmation that closed the selection.
            if data.get("sealed") or missing:
                return False
            if kind == "Stop":
                # An answer that used no other tool is certified once, and that opens nothing: work
                # continued in this generation still has to confirm the selection first.
                if not data.get("answered"):
                    data["answered"] = True
                    report(receipt(args, data, sid, groups, base, sealed_by="hook", trigger={"event": kind}))
                return True
            data["sealed"] = True
            binding = {"confirmation": confirmed} if confirmed else {}
            report(receipt(args, data, sid, groups, base, sealed_by="hook", trigger={"event": kind, **trigger}, **binding))
            return True

        if kind == "Stop":
            # The model has answered after every delivery, so no tool batch is still open.
            data["loading"] = False
            return {} if ready or seal() else stop_failure(event, instructions + " Pending: " + ", ".join(missing))
        if kind != "PreToolUse":
            return {}
        tool = event.get("tool_name")
        value = event.get("tool_input", {})
        name = relative(args.rulebook, value.get("file_path")) if tool == "Read" else None
        def observe():
            tool_id = event.get("tool_use_id")
            if isinstance(tool_id, str) and tool_id and data.get("generation"):
                data.setdefault("inflight", {})[tool_id] = data["generation"]
            return {}
        def startup(confirming=None):
            # Every startup call reopens the selection: it withdraws an earlier confirmation and an
            # earlier Stop certificate, and holds the rest of its tool batch.
            data.update(loading=True, confirmed=None, confirming=confirming, answered=False)

        if tool == "Read" and confirms(args.state_dir, sid, value.get("file_path")):
            # The command-free acknowledgement step. The hook decides one call at a time and cannot
            # see what else a tool batch will hold, so only the model can say its selection is closed.
            # It counts as the model's last startup call: every requested read delivered and seen,
            # which excludes a batch that already holds a startup call.
            late = bool(data.get("loading")) and not data.get("sealed")
            confirmation(args.state_dir, sid).write_text(status(data, missing, late))
            if data.get("sealed"):
                return {}
            tool_id = event.get("tool_use_id")
            startup(tool_id if not missing and not late and isinstance(tool_id, str) and tool_id else None)
            return observe()
        if ready:
            if name or (tool == "Skill" and value.get("skill") == "init-rulebook"):
                return observe()
            return {}

        def load(selection=None):
            # A startup call. Its result reaches the model only after this tool batch, so no call of
            # the same batch may seal; before the seal a rule/reference Read also declares selection.
            # The path must be readable when requested; if it disappears afterwards it stays pending.
            # Any startup call withdraws an earlier confirmation: the confirmation comes last.
            if not data.get("sealed"):
                startup()
                if (selection and selection not in base and selection not in data["requested"]
                        and selectable(args.rulebook, groups, selection)):
                    data["requested"].append(selection)
            return observe()

        if tool == "Read" and name:
            if name == "AGENTS.md" or name == "skills/init-rulebook/SKILL.md":
                return load()
            if (name.startswith("rules/") and Path(name).suffix == ".md"
                    and not any(part.startswith(".") for part in Path(name).parts)):
                top = Path(name).parts[1]
                if not groups.get(top, "").startswith("Action-gated") and top not in ACTION_REFERENCE_DIRS:
                    return load(name)
        if (tool == "Glob" and relative(args.rulebook, value.get("path")) == "rules"
                and value.get("pattern") in ("*", "*.md")):
            if not data.get("sealed"):
                startup()
            return {}
        if tool == "Skill" and value.get("skill") == "init-rulebook":
            return load()
        if tool == "Bash" and is_completion(args, value.get("command"), sid, data.get("generation", "missing-startup")):
            return {}
        # Any other call is project, specialist, connector or just-in-time rule access. It seals and runs
        # once the model has confirmed its selection with complete evidence and that batch has ended,
        # so an action-gated rule can be the first action after startup but never part of it. The
        # passing of tool batches alone admits nothing: a later call of any batch may request a rule.
        if (data.get("confirmed") and not data.get("loading")
                and seal(data["confirmed"], tool=tool, tool_use_id=event.get("tool_use_id"))):
            return observe() if name else {}
        waiting = missing or (
            ["a later turn (calls issued in a tool batch with startup calls wait for its results; reissue "
             "this call next turn)"] if data.get("loading") else
            ["selection confirmation (Read " + str(confirmation(args.state_dir, sid))
             + " in a tool batch of its own; no command is involved)"])
        reason = instructions + " Pending: " + ", ".join(waiting)
        return {"hookSpecificOutput": {"hookEventName": kind, "permissionDecision": "deny", "permissionDecisionReason": reason}}


def hook_python():
    """The interpreter written to settings, independent of the one running this command."""
    if sys.platform != "darwin":
        return sys.executable
    try:
        subprocess.run([MAC_PYTHON, "-c", ""], check=True, capture_output=True, timeout=10)
    except (OSError, subprocess.SubprocessError) as error:
        raise ValueError("system Python is unavailable; run xcode-select --install") from error
    return MAC_PYTHON


def definition(args):
    command = shlex.join([*prefix(args, hook_python()), "hook"])
    result = {}
    for event in EVENTS:
        entry = {"type": "command", "command": command, "timeout": 10}
        if event == "PreToolUse":
            entry["onFailure"] = "block"
        group = {"hooks": [entry]}
        if event in ("PreToolUse", "Stop", "InstructionsLoaded"):  # PostToolBatch takes no matcher
            group["matcher"] = "*"
        if event == "PostToolUse":
            group["matcher"] = "Read|Skill"
        result[event] = [group]
    return result


def owned(entry):
    try:
        words = shlex.split(entry.get("command", ""))
        return len(words) > 1 and Path(words[1]).name == SCRIPT.name and words[-1] == "hook"
    except (AttributeError, ValueError):
        return False


def configure(args):
    if fcntl is None:
        raise ValueError("this hook adapter is not installed on Windows")
    executable = args.claude or shutil.which("claude")
    if not executable:
        raise ValueError("Claude Code is required")
    version = subprocess.check_output([executable, "--version"], text=True, timeout=10)
    match = re.search(r"(\d+)\.(\d+)\.(\d+)", version)
    if not match or tuple(map(int, match.groups())) < (2, 1, 326):
        raise ValueError("Claude Code 2.1.326+ is required for fail-closed hook errors and tool-batch boundaries")
    path = args.settings.resolve()
    data = json.loads(path.read_text()) if path.exists() else {}
    if not isinstance(data, dict) or not isinstance(data.get("hooks", {}), dict):
        raise ValueError("settings/hooks must be objects")
    if data.get("disableAllHooks") is True or data.get("allowManagedHooksOnly") is True:
        raise ValueError("settings disable user hooks; preserve that setting and report the conflict")
    hooks = dict(data.get("hooks", {}))
    expected = definition(args)
    for event, groups in expected.items():
        existing = hooks.get(event, [])
        if not isinstance(existing, list) or any(not isinstance(g, dict) or not isinstance(g.get("hooks"), list) for g in existing):
            raise ValueError("invalid hook group")
        found = [{**g, "hooks": [h for h in g["hooks"] if owned(h)]} for g in existing if any(owned(h) for h in g["hooks"])]
        if args.action == "check" and found != groups:
            raise ValueError("startup hooks drifted; run make restore-claude-rulebook")
        kept = [{**g, "hooks": [h for h in g["hooks"] if not owned(h)]} for g in existing]
        hooks[event] = [g for g in kept if g["hooks"]] + groups
    if args.action == "restore":
        write(path, {**data, "hooks": hooks})
    print("Claude rulebook hooks: " + args.action + " OK")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("hook", "complete", "restore", "check"))
    parser.add_argument("--rulebook", type=Path, default=Path.home() / ".agents")
    parser.add_argument("--state-dir", type=Path, default=Path.home() / ".claude/state/rulebook")
    parser.add_argument("--settings", type=Path, default=Path.home() / ".claude/settings.json")
    parser.add_argument("--session")
    parser.add_argument("--generation")
    parser.add_argument("--rules", nargs="*", default=[])
    parser.add_argument("--claude")
    args = parser.parse_args()
    args.rulebook = args.rulebook.expanduser().resolve()
    args.state_dir = args.state_dir.expanduser().resolve()
    event = {}
    try:
        if args.action in ("restore", "check"):
            configure(args)
        elif args.action == "hook":
            event = json.load(sys.stdin)
            # Evidence records go to stderr: the host logs them with the callback, the model never sees them.
            print(json.dumps(hook(args, event, lambda record: print(json.dumps(record), file=sys.stderr))))
        else:
            groups, base = inventory(args.rulebook)
            with session(args, args.session) as data:
                if not args.generation or args.generation != data.get("generation"):
                    print("Checkpoint belongs to a different prompt/context; use the current hook command.", file=sys.stderr)
                    return 2
                # Explicit declaration for harness callers; the hook seals the same evidence unaided.
                data.update(selected=args.rules, sealed=False)
                required(args.rulebook, args.rules, groups, base)
                missing = pending(args, data, groups, base)
                data["requested"] = list(args.rules)
                if missing:
                    print("Complete reads still needed: " + ", ".join(missing), file=sys.stderr)
                    return 2
                data["sealed"] = True
                print(json.dumps(receipt(args, data, args.session, groups, base)))
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
        # Settings/prompt/tool payloads may contain secrets. Do not echo parser
        # excerpts or arbitrary input in errors. PreToolUse fails closed.
        message = "Rulebook checkpoint failed; verify inventory, full reads and hook setup."
        if args.action == "hook" and isinstance(event, dict) and event.get("hook_event_name") == "Stop":
            print(json.dumps(stop_failure(event, message)))
            return 0
        print(message, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
