"""Exercise the actual hook boundary with disposable rulebooks and sessions."""
import importlib.util
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
import uuid
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/claude-rulebook.py"
spec = importlib.util.spec_from_file_location("claude_rulebook", SCRIPT)
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)
check_spec = importlib.util.spec_from_file_location("check_rulebook", ROOT / "scripts/check-rulebook-startup.py")
checker = importlib.util.module_from_spec(check_spec)
check_spec.loader.exec_module(checker)


@unittest.skipIf(gate.fcntl is None, "Mac/POSIX hook adapter")
class StartupCheckpointTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name).resolve()
        self.book = root / "agents"
        shutil.copytree(ROOT / "agents/rules", self.book / "rules")
        shutil.copy2(ROOT / "agents/AGENTS.md", self.book / "AGENTS.md")
        skill = self.book / "skills/init-rulebook/SKILL.md"
        skill.parent.mkdir(parents=True)
        shutil.copy2(ROOT / "agents/skills/init-rulebook/SKILL.md", skill)
        self.args = SimpleNamespace(rulebook=self.book, state_dir=root / "state")
        self.sid = "fixture-session"
        self.source = root / "project/src/Menu.tsx"
        self.source.parent.mkdir(parents=True)
        self.source.write_text("export const Menu = () => <button>Menu</button>;\n")
        self.records = []
        self.event("SessionStart")

    def event(self, kind, **values):
        return gate.hook(self.args, {"hook_event_name": kind, "session_id": self.sid, **values}, self.records.append)

    def state(self):
        with gate.session(self.args, self.sid) as data:
            return json.loads(json.dumps(data))

    def receipts(self):
        return [r for r in self.records if r.get("rulebook_ready")]

    def batch(self):
        # The host reports that every result of the current tool batch reached the model.
        self.event("PostToolBatch", tool_calls=[])

    def confirm(self, tool_id=None):
        # The command-free acknowledgement step: a Read of the session's confirmation file. Returns
        # the status text that Read would hand the model.
        locate = getattr(gate, "confirmation", None)
        if locate is None:
            self.fail("the hook supplies no selection confirmation step")
        path = locate(self.args.state_dir, self.sid)
        values = {"tool_name": "Read", "tool_use_id": tool_id or uuid.uuid4().hex, "tool_input": {"file_path": str(path)}}
        self.assertEqual(self.event("PreToolUse", **values), {}, "the confirmation read is a startup call")
        status = path.read_text()
        self.event("PostToolUse", **values, tool_response={"type": "text", "file": {"filePath": str(path), "content": status}})
        return status

    def before(self, tool="Read", **values):
        return self.event("PreToolUse", tool_name=tool,
                          tool_input=values or {"file_path": str(self.source)})

    def denied(self, result):
        return result.get("hookSpecificOutput", {}).get("permissionDecision") == "deny"

    def read(self, name, **metadata):
        path = self.book / name
        content = path.read_text()
        lines = len(content.splitlines())
        file = {"filePath": str(path), "content": content.rstrip("\n"),
                "startLine": 1, "numLines": lines, "totalLines": lines, **metadata}
        tool_id = uuid.uuid4().hex
        self.event("PreToolUse", tool_name="Read", tool_use_id=tool_id, tool_input={"file_path": str(path)})
        self.event("PostToolUse", tool_name="Read", tool_use_id=tool_id, tool_input={"file_path": str(path)},
                   tool_response={"type": "text", "file": file})

    def loader(self):
        tool_id = uuid.uuid4().hex
        self.event("PreToolUse", tool_name="Skill", tool_use_id=tool_id, tool_input={"skill": "init-rulebook"})
        self.event("PostToolUse", tool_name="Skill", tool_use_id=tool_id, tool_input={"skill": "init-rulebook"},
                   tool_response={"success": True, "commandName": "init-rulebook"})

    def bootstrap(self):
        _, base = gate.inventory(self.book)
        with gate.session(self.args, self.sid) as data:
            native = not data.get("started") or data.get("accept_native")
        for name in base:
            if native:
                self.event("InstructionsLoaded", file_path=str(self.book / name))
            else:
                self.read(name)
        self.loader()

    def complete(self, *rules, ok=True):
        with gate.session(self.args, self.sid) as data:
            generation = data.get("generation", "missing-startup")
        result = subprocess.run([*gate.prefix(self.args), "complete", "--session", self.sid,
                                 "--generation", generation, "--rules", *rules], capture_output=True, text=True)
        self.assertEqual(result.returncode == 0, ok, result.stdout + result.stderr)
        return result

    def test_skipped_loader_and_invocation_without_reads_do_not_unlock_work(self):
        self.assertTrue(self.denied(self.before()))
        self.assertTrue(self.denied(self.before("Bash", command="cat src/Menu.tsx")))
        self.bootstrap()
        self.complete("rules/20-code-posture.md", ok=False)
        self.assertTrue(self.denied(self.before()))
        self.assertEqual(self.event("Stop")["decision"], "block")

    def test_complete_selected_rules_and_references_unlock_without_preloading_gates(self):
        self.bootstrap()
        selected = ["rules/20-code-posture.md", "rules/11-skill-routing.md",
                    "rules/routing/design-interface.md", "rules/routing/interface/review.md"]
        for name in selected:
            self.read(name)
        result = self.complete(*selected)
        self.assertEqual(json.loads(result.stdout)["selected"], selected)
        self.assertFalse(self.denied(self.before()))
        self.assertEqual(self.event("Stop"), {})
        self.assertNotIn("02-attribution.md", result.stdout)
        self.assertNotIn("07-worktree-lifecycle.md", result.stdout)

    def test_none_selected_does_not_require_code_or_web_rules(self):
        self.bootstrap()
        result = self.complete()
        self.assertEqual(json.loads(result.stdout)["selected"], [])
        self.assertFalse(self.denied(self.before()))

    def test_host_browser_reference_selected_without_loading_other_host_workflows(self):
        self.bootstrap()
        selected = ["rules/04-host-tooling.md", "rules/host-tooling/browser.md"]
        for name in selected:
            self.read(name)
        result = self.complete(*selected)
        receipt = json.loads(result.stdout)
        self.assertEqual(receipt["selected"], selected)
        self.assertFalse(self.denied(self.before()))
        for name in ("nimbalyst", "processes", "reports"):
            self.assertNotIn(f"rules/host-tooling/{name}.md", receipt["evidence"])
        self.assertNotIn("rules/02-attribution.md", receipt["evidence"])
        self.assertNotIn("rules/07-worktree-lifecycle.md", receipt["evidence"])

    def test_partial_failed_and_content_mismatched_reads_cannot_complete(self):
        self.bootstrap()
        name = "rules/20-code-posture.md"
        for metadata in ({"startLine": 2}, {"numLines": 1}, {"content": "shortened"},
                         {"numLines": None, "totalLines": None}):
            with self.subTest(metadata=metadata):
                self.read(name, **metadata)
                self.complete(name, ok=False)
                self.assertTrue(self.denied(self.before()))
        self.event("PostToolUseFailure", tool_name="Read", tool_input={"file_path": str(self.book / name)})
        self.complete(name, ok=False)
        self.read(name)
        self.complete(name)

    def test_reading_loader_directly_is_supported_without_bash_work_escape(self):
        _, base = gate.inventory(self.book)
        for name in base:
            self.read(name)
        self.read("skills/init-rulebook/SKILL.md")
        self.complete()
        self.assertFalse(self.denied(self.before()))

    def test_stale_content_recloses_checkpoint(self):
        self.bootstrap()
        name = "rules/20-code-posture.md"
        self.read(name)
        self.complete(name)
        path = self.book / name
        path.write_text(path.read_text() + "\nUpdated rule.\n")
        self.assertTrue(self.denied(self.before()))
        self.read(name)
        self.complete(name)

    def test_prompt_reselects_and_compaction_clears_previous_read_evidence(self):
        self.bootstrap()
        self.read("rules/20-code-posture.md")
        self.complete("rules/20-code-posture.md")
        old = self.state()["generation"]
        self.event("UserPromptSubmit")
        state = self.state()
        self.assertEqual((state["sealed"], state["selected"], state["requested"]), (False, None, []))
        self.assertNotEqual(state["generation"], old)
        # The new prompt is sealed for its own generation and selection, once that selection has been
        # confirmed. Reads delivered earlier in this context still count as evidence but are not
        # silently carried over as selected.
        self.assertTrue(self.denied(self.before()))
        self.batch()
        self.assertTrue(self.denied(self.before()))
        self.assertIn("selection for this request: confirmed", self.confirm())
        self.batch()
        self.assertFalse(self.denied(self.before()))
        self.assertEqual((self.receipts()[-1]["generation"], self.receipts()[-1]["selected"]), (state["generation"], []))
        self.complete()
        self.event("SessionStart", source="compact")
        self.complete(ok=False)
        self.batch()
        self.assertTrue(self.denied(self.before()))
        self.assertTrue(self.denied(self.before("Skill", skill="knap")))
        self.assertEqual(self.event("Stop")["decision"], "block")
        self.assertEqual(len(self.receipts()), 1)
        self.bootstrap()
        self.complete()

    def test_native_imports_observed_before_first_start_are_retained(self):
        self.sid = "new-session"
        for name in gate.inventory(self.book)[1]:
            self.event("InstructionsLoaded", file_path=str(self.book / name))
        self.event("SessionStart")
        # Skill calls are not imports and must happen after session startup.
        self.loader()
        self.complete()

    def test_old_read_and_native_callbacks_cannot_repopulate_compacted_context(self):
        name = "rules/20-code-posture.md"
        path = self.book / name
        self.event("PreToolUse", tool_name="Read", tool_use_id="old-read", tool_input={"file_path": str(path)})
        self.event("SessionStart", source="compact")
        self.event("InstructionsLoaded", file_path=str(self.book / "AGENTS.md"))
        self.event("PostToolUse", tool_name="Read", tool_use_id="old-read", tool_input={"file_path": str(path)},
                   tool_response={"file": {"content": path.read_text(), "startLine": 1,
                       "numLines": len(path.read_text().splitlines()), "totalLines": len(path.read_text().splitlines())}})
        with gate.session(self.args, self.sid) as data:
            self.assertFalse(data["native"])
            self.assertFalse(data["reads"])
        self.bootstrap()
        self.complete(name, ok=False)

    def test_action_gates_and_outside_paths_stay_closed_during_startup(self):
        gates = ("rules/02-attribution.md", "rules/lifecycle/integration.md")
        # The bootstrap allowlist reaches nothing outside the canonical startup reads.
        self.assertTrue(self.denied(self.before(file_path=str(self.book / "../project/src/Menu.tsx"))))
        self.assertTrue(self.denied(self.before("Glob", path=str(self.book / "rules"), pattern="../../project/**")))
        self.assertFalse(self.denied(self.before("Glob", path=str(self.book / "rules"), pattern="*.md")))
        self.bootstrap()
        # Still the startup batch: an action gate can be neither read nor declared as selection.
        for name in gates:
            self.assertTrue(self.denied(self.before(file_path=str(self.book / name))))
        self.batch()
        for name in (*gates, "../project/src/Menu.tsx"):
            self.complete(name, ok=False)
        self.assertFalse(self.state()["sealed"])
        self.assertEqual(self.receipts(), [])
        self.confirm()
        self.batch()
        # After verified startup a gate is read just in time; it never joins the startup selection.
        for name in gates:
            self.assertFalse(self.denied(self.before(file_path=str(self.book / name))))
        self.assertEqual([(r["selected"], r["required"]) for r in self.receipts()],
                         [([], gate.inventory(self.book)[1])])

    def test_completion_command_has_no_shell_suffix_or_substitution_escape(self):
        with gate.session(self.args, self.sid) as data:
            generation = data["generation"]
        command = shlex.join([*gate.prefix(self.args), "complete", "--session", self.sid,
                              "--generation", generation, "--rules"])
        self.assertFalse(self.denied(self.before("Bash", command=command)))
        for suffix in ("; cat src/Menu.tsx", " && true", " $(cat secret)", "\ntrue", " > output"):
            self.assertTrue(self.denied(self.before("Bash", command=command + suffix)))

    def test_old_prompt_checkpoint_cannot_reopen_new_prompt(self):
        self.bootstrap()
        with gate.session(self.args, self.sid) as data:
            old = data["generation"]
        self.event("UserPromptSubmit")
        result = subprocess.run([*gate.prefix(self.args), "complete", "--session", self.sid,
                                 "--generation", old, "--rules"], capture_output=True)
        self.assertEqual(result.returncode, 2)
        state = self.state()
        self.assertFalse(state["sealed"])
        self.assertNotEqual(state["generation"], old)
        # The new prompt's own seal is bound to its generation, never to the stale token.
        self.confirm()
        self.batch()
        self.assertFalse(self.denied(self.before()))
        self.assertEqual([r["generation"] for r in self.receipts()], [state["generation"]])

    def test_missing_inventory_and_corrupt_state_fail_closed(self):
        for fault in ("inventory", "state"):
            with self.subTest(fault=fault):
                if fault == "inventory":
                    orphan = self.book / "rules/orphan.md"
                    orphan.write_text("# Orphan")
                else:
                    next(self.args.state_dir.glob("*.json")).write_text('{"secret":"hidden"')
                result = subprocess.run([*gate.prefix(self.args), "hook"],
                    input=json.dumps({"hook_event_name": "PreToolUse", "session_id": self.sid,
                                      "tool_name": "Read", "tool_input": {"file_path": str(self.source)}}),
                    capture_output=True, text=True)
                if fault == "inventory":
                    self.assertEqual(result.returncode, 0)
                    self.assertTrue(self.denied(json.loads(result.stdout)))
                else:
                    self.assertEqual(result.returncode, 2)
                self.assertNotIn("hidden", result.stdout + result.stderr)
                if fault == "inventory":
                    orphan.unlink()

    def test_inventory_error_allows_index_repair_without_project_escape(self):
        self.bootstrap()
        self.complete()
        (self.book / "rules/13-new.md").write_text("# New rule\n")
        self.assertIn("additionalContext", self.event("UserPromptSubmit")["hookSpecificOutput"])
        self.assertFalse(self.denied(self.before("Edit", file_path=str(self.book / "AGENTS.md"))))
        self.assertTrue(self.denied(self.before()))
        self.assertTrue(self.denied(self.before("Write", file_path=str(self.source))))
        index = self.book / "AGENTS.md"
        index.write_text(index.read_text().replace("## Always on", "## Activate for fixture work\n\n- [New](./rules/13-new.md)\n\n## Always on"))
        self.bootstrap()
        self.complete()
        self.assertFalse(self.denied(self.before()))

    def test_failed_or_missing_start_recovers_with_fresh_explicit_reads(self):
        self.sid = "missed-start"
        self.event("UserPromptSubmit")
        self.assertTrue(self.denied(self.before()))
        self.bootstrap()
        self.complete()
        self.assertFalse(self.denied(self.before()))

    def test_subagent_events_never_change_parent_proof_or_receive_its_token(self):
        self.bootstrap()
        self.complete()
        with gate.session(self.args, self.sid) as data:
            before = json.loads(json.dumps(data))
        self.event("UserPromptSubmit", agent_id="child")
        self.event("PostToolUse", agent_id="child", tool_name="Skill", tool_input={"skill": "init-rulebook"})
        with gate.session(self.args, self.sid) as data:
            self.assertEqual(data, before)
        self.event("UserPromptSubmit")
        with gate.session(self.args, self.sid) as data:
            command = shlex.join([*gate.prefix(self.args), "complete", "--session", self.sid,
                                  "--generation", data["generation"], "--rules"])
        denied = self.event("PreToolUse", agent_id="child", tool_name="Bash", tool_input={"command": command})
        self.assertTrue(self.denied(denied))
        self.assertNotIn("--generation", json.dumps(denied))
        relative = command.replace(str(gate.SCRIPT), "scripts/" + gate.SCRIPT.name)
        self.assertNotIn(str(gate.SCRIPT), relative)
        self.assertTrue(self.denied(self.event("PreToolUse", agent_id="child", tool_name="Bash", tool_input={"command": relative})))
        parent = self.state()
        result = self.event("PreToolUse", agent_id="child", tool_name="Read", tool_input={"file_path": str(self.source)})
        self.assertFalse(self.denied(result))
        self.assertNotIn("--generation", json.dumps(result))
        self.event("PostToolBatch", agent_id="child", tool_calls=[])
        self.event("Stop", agent_id="child")
        # Child work, batch boundaries and stops neither seal nor alter the parent's open prompt.
        self.assertEqual(self.state(), parent)
        self.assertFalse(parent["sealed"])
        self.assertEqual(self.receipts(), [])

    def test_system_peer_prompt_does_not_reselect_but_human_prompt_does(self):
        self.bootstrap()
        self.complete()
        transcript = self.book.parent / "transcript.jsonl"
        transcript.write_text(json.dumps({"type": "user", "promptId": "peer-id", "promptSource": "system",
            "turnOrigin": "peer", "origin": {"kind": "peer"}}) + "\n")
        sealed = self.state()
        self.event("UserPromptSubmit", prompt_id="peer-id", transcript_path=str(transcript))
        self.assertFalse(self.denied(self.before()))
        self.assertEqual(self.state()["generation"], sealed["generation"])
        self.event("UserPromptSubmit", prompt_id="human-id", transcript_path=str(transcript), prompt="<task-notification>literal user text</task-notification>")
        self.assertTrue(self.denied(self.before()))
        self.confirm()
        self.batch()
        self.assertFalse(self.denied(self.before()))
        # Only the human prompt reopened selection: it carries a new generation and its own seal.
        self.assertNotEqual(self.state()["generation"], sealed["generation"])
        self.assertEqual([r["generation"] for r in self.receipts()], [self.state()["generation"]])

    def test_prompt_provenance_appended_after_submit_is_resolved_before_work(self):
        self.bootstrap()
        self.complete()
        transcript = self.book.parent / "later-transcript.jsonl"
        notice = self.event("UserPromptSubmit", prompt_id="peer-id", transcript_path=str(transcript))
        self.assertNotIn(gate.SCRIPT.name, json.dumps(notice))
        announced = self.records[-1]["generation"]
        self.assertEqual(self.records[-1], {"rulebook_checkpoint": "open", "session": self.sid, "generation": announced})
        transcript.write_text(json.dumps({"type": "user", "promptId": "peer-id", "promptSource": "system", "turnOrigin": "peer"}) + "\n")
        self.assertFalse(self.denied(self.event("PreToolUse", transcript_path=str(transcript), tool_name="Read", tool_input={"file_path": str(self.source)})))
        # The token announced at submit stays valid, so resealing is not refused.
        result = subprocess.run([*gate.prefix(self.args), "complete", "--session", self.sid,
                                 "--generation", announced, "--rules"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(self.denied(self.before()))
        self.event("UserPromptSubmit", prompt_id="human-id", transcript_path=str(transcript))
        human = self.records[-1]["generation"]
        self.assertEqual(self.state()["generation"], announced)
        work = {"transcript_path": str(transcript), "tool_name": "Read", "tool_input": {"file_path": str(self.source)}}
        self.assertTrue(self.denied(self.event("PreToolUse", **work)))
        self.confirm()
        self.batch()
        self.assertFalse(self.denied(self.event("PreToolUse", **work)))
        self.assertEqual((self.state()["generation"], self.receipts()[-1]["generation"]), (human, human))

    def test_complete_startup_evidence_seals_without_an_assistant_command(self):
        # Regression: a command-prohibited request could never seal, so its specialist stayed denied
        # with "Pending: selection declaration" after every required read had been delivered.
        notice = json.dumps(self.event("UserPromptSubmit"))
        for word in (gate.SCRIPT.name, "--generation", "Bash"):
            self.assertNotIn(word, notice)
        self.bootstrap()
        rule = "rules/11-skill-routing.md"
        self.read(rule)
        self.batch()
        # The hook names its own acknowledgement step; it is a Read, never a command.
        waiting = self.before("Skill", skill="knap")["hookSpecificOutput"]["permissionDecisionReason"]
        step = str(gate.confirmation(self.args.state_dir, self.sid))
        self.assertIn(step, notice)
        self.assertIn("Pending: selection confirmation (Read " + step, waiting)
        self.assertIn(rule, self.confirm("confirm"))
        self.batch()
        admitted = self.event("PreToolUse", tool_name="Skill", tool_use_id="specialist", tool_input={"skill": "knap"})
        self.assertEqual(admitted, {})
        state = self.state()
        self.assertEqual((state["sealed"], state["selected"]), (True, [rule]))
        receipt, = self.receipts()
        _, base = gate.inventory(self.book)
        self.assertEqual(receipt["trigger"], {"event": "PreToolUse", "tool": "Skill", "tool_use_id": "specialist"})
        self.assertEqual(receipt["confirmation"], "confirm")
        self.assertEqual((receipt["sealed_by"], receipt["session"], receipt["generation"], receipt["selected"]),
                         ("hook", self.sid, state["generation"], [rule]))
        self.assertEqual(receipt["required"], [*base, rule])
        self.assertEqual(receipt["evidence"][rule], {"sha256": gate.digest(self.book / rule), "source": "Read"})
        self.assertEqual({receipt["evidence"][name]["source"] for name in base}, {"InstructionsLoaded"})
        self.assertEqual(receipt["loader_sha256"], gate.digest(self.book / "skills/init-rulebook/SKILL.md"))
        self.assertFalse(self.denied(self.before()))
        self.assertEqual(self.event("Stop"), {})
        self.assertEqual(len(self.receipts()), 1)

    def test_answer_without_other_tools_is_certified_at_stop(self):
        self.bootstrap()
        self.assertEqual(self.event("Stop"), {})
        receipt, = self.receipts()
        self.assertEqual((receipt["trigger"], receipt["selected"]), ({"event": "Stop"}, []))
        self.assertNotIn("confirmation", receipt)
        self.assertEqual(self.event("Stop"), {})
        self.assertEqual(len(self.receipts()), 1)

    def test_stop_certificate_opens_no_tools_without_confirmation(self):
        # Regression: an answer certified at Stop left the generation sealed, so work continued by a
        # peer report or another Stop hook ran unconfirmed, even ahead of a rule in its own batch.
        rule = "rules/20-code-posture.md"
        self.bootstrap()
        self.batch()
        self.assertEqual(self.event("Stop"), {})
        held = self.before()
        self.assertTrue(self.denied(held), "work admitted after a Stop certificate without confirmation")
        self.assertIn("Pending: selection confirmation", held["hookSpecificOutput"]["permissionDecisionReason"])
        self.assertEqual(self.event("PreToolUse", tool_name="Read", tool_use_id="late-rule",
                                    tool_input={"file_path": str(self.book / rule)}), {})
        self.assertFalse(self.state()["sealed"])
        self.batch()
        stopped = self.event("Stop")
        self.assertEqual(stopped["decision"], "block")
        self.assertIn("Pending: " + rule, stopped["reason"])
        self.read(rule)
        self.batch()
        self.assertEqual(self.event("Stop"), {})
        self.assertTrue(self.denied(self.before()))
        self.confirm("confirmed")
        self.batch()
        self.assertFalse(self.denied(self.before()))
        self.assertEqual([(r["trigger"]["event"], r["selected"], r.get("confirmation")) for r in self.receipts()],
                         [("Stop", [], None), ("Stop", [rule], None), ("PreToolUse", [rule], "confirmed")])

    def test_other_spellings_of_a_rule_path_are_the_same_rule(self):
        # Regression: on a case-insensitive volume a differently cased path reached the same file but
        # matched neither the index nor the action gates, so a gated rule could be read as the first
        # call and was counted as startup selection.
        gates = ("rules/02-ATTRIBUTION.md", "rules/LIFECYCLE/integration.md", "RULES/07-Worktree-Lifecycle.md")

        def early():
            for name in gates:
                self.assertTrue(self.denied(self.before(file_path=str(self.book / name))), name + " read before verified startup")
            self.assertEqual(self.state()["requested"], [])
        early()
        self.bootstrap()
        early()
        self.batch()
        for name in ("rules/02-ATTRIBUTION.md", "rules/20-CODE-posture.md"):
            self.complete(name, ok=False)
        # A selectable rule under another spelling is requested, and stays pending, under its own name.
        self.assertEqual(self.event("PreToolUse", tool_name="Read", tool_use_id="cased",
                                    tool_input={"file_path": str(self.book / "rules/20-CODE-Posture.md")}), {})
        self.assertEqual(self.state()["requested"], ["rules/20-code-posture.md"])
        self.batch()
        held = self.before()
        self.assertIn("Pending: rules/20-code-posture.md", held["hookSpecificOutput"]["permissionDecisionReason"])
        self.assertEqual(self.receipts(), [])

    def test_unresolvable_user_path_is_refused_without_a_crash(self):
        # Regression: "~unknown-user/..." made path resolution raise, so the callback died with a traceback.
        result = subprocess.run([*gate.prefix(self.args), "hook"], capture_output=True, text=True,
            input=json.dumps({"hook_event_name": "PreToolUse", "session_id": self.sid, "tool_name": "Read",
                              "tool_input": {"file_path": "~no-such-user-in-this-fixture/x.md"}}))
        self.assertEqual(result.returncode, 0, "callback crashed: " + result.stderr.strip()[-120:])
        self.assertTrue(self.denied(json.loads(result.stdout)))
        self.assertNotIn("Traceback", result.stderr)

    def test_incomplete_startup_evidence_never_seals_specialist_or_project_access(self):
        rule = "rules/11-skill-routing.md"
        _, base = gate.inventory(self.book)

        def closed(expected):
            for attempt in (self.before("Skill", skill="knap"), self.before(),
                            self.before("Read", file_path=str(self.book / "skills/knap/SKILL.md")),
                            self.before("Bash", command="cat src/Menu.tsx")):
                self.assertTrue(self.denied(attempt))
                self.assertIn(expected, attempt["hookSpecificOutput"]["permissionDecisionReason"])
            self.assertEqual(self.event("Stop")["decision"], "block")
            self.assertFalse(self.state()["sealed"])
            self.assertEqual(self.receipts(), [])

        # Native always-on delivery alone: the loader was never delivered.
        for name in base:
            self.event("InstructionsLoaded", file_path=str(self.book / name))
        self.batch()
        closed("Pending: init-rulebook")
        # A loader invocation that did not succeed is not delivery.
        self.event("PreToolUse", tool_name="Skill", tool_use_id="failed", tool_input={"skill": "init-rulebook"})
        self.event("PostToolUse", tool_name="Skill", tool_use_id="failed", tool_input={"skill": "init-rulebook"},
                   tool_response={"success": False, "commandName": "init-rulebook"})
        self.batch()
        closed("Pending: init-rulebook")
        self.loader()
        # A selected rule that was only requested, then only partly returned, is still pending.
        self.event("PreToolUse", tool_name="Read", tool_use_id="attempt", tool_input={"file_path": str(self.book / rule)})
        self.batch()
        closed("Pending: " + rule)
        self.read(rule, numLines=1)
        self.batch()
        closed("Pending: " + rule)
        # Confirming while a requested rule is undelivered confirms nothing.
        status = self.confirm()
        self.assertIn("not confirmed", status)
        self.assertIn(rule, status)
        self.batch()
        closed("Pending: " + rule)
        # The index changed after delivery: the stale native import no longer counts.
        index = self.book / "AGENTS.md"
        original = index.read_text()
        index.write_text(original + "\nLater note.\n")
        self.read(rule)
        self.batch()
        closed("Pending: AGENTS.md")
        index.write_text(original)
        # After compaction nothing delivered earlier certifies the new context.
        self.event("SessionStart", source="compact")
        self.batch()
        closed("Pending: init-rulebook, AGENTS.md")
        self.loader()
        for name in base[1:]:
            self.read(name)
        self.batch()
        closed("Pending: AGENTS.md")
        self.read("AGENTS.md")
        self.batch()
        self.confirm()
        self.batch()
        self.assertFalse(self.denied(self.before("Skill", skill="knap")))
        self.assertEqual([r["selected"] for r in self.receipts()], [[]])

    def test_call_batched_with_startup_reads_cannot_seal(self):
        # Results of a batch reach the model only afterwards: a specialist requested alongside the
        # loader or a rule read was chosen before the model could see the index or that rule.
        self.bootstrap()
        late = self.before("Skill", skill="knap")
        self.assertTrue(self.denied(late))
        self.assertIn("Pending: a later turn", late["hookSpecificOutput"]["permissionDecisionReason"])
        self.assertTrue(self.denied(self.before()))
        self.batch()
        self.read("rules/11-skill-routing.md")
        self.assertTrue(self.denied(self.before("Skill", skill="knap")))
        self.assertEqual(self.receipts(), [])
        self.batch()
        # The confirmation is a startup call too: nothing issued alongside it runs.
        self.confirm()
        late = self.before("Skill", skill="knap")
        self.assertTrue(self.denied(late))
        self.assertIn("Pending: a later turn", late["hookSpecificOutput"]["permissionDecisionReason"])
        self.batch()
        self.assertFalse(self.denied(self.before("Skill", skill="knap")))
        self.assertEqual([r["selected"] for r in self.receipts()], [["rules/11-skill-routing.md"]])

    def test_mixed_batch_after_a_startup_batch_holds_project_work_in_both_orders(self):
        # Regression: after a standalone startup batch, the project callback of a later mixed batch
        # could arrive first, seal an empty selection and run before the newly selected rule had
        # reached the model. The hook sees one call at a time, so only an explicit confirmation after
        # every requested read may admit work; the passing of tool batches never does.
        rule = "rules/20-code-posture.md"
        for prompt in ("fresh prompt", "follow-up prompt"):
            for order in ("project first", "rule first"):
                with self.subTest(prompt=prompt, order=order):
                    self.sid = prompt + ", " + order
                    self.records.clear()
                    self.event("SessionStart")
                    self.event("UserPromptSubmit", prompt_id="first")
                    self.bootstrap()
                    self.batch()
                    if prompt == "follow-up prompt":
                        # The first prompt finishes through the explicit completion path.
                        self.complete()
                        self.assertFalse(self.denied(self.before()))
                        self.event("UserPromptSubmit", prompt_id="follow-up")
                        self.loader()
                        self.batch()
                    generation = self.records[-1 if prompt == "follow-up prompt" else 1]["generation"]
                    sealed_before = len(self.receipts())

                    def request():
                        return self.event("PreToolUse", tool_name="Read", tool_use_id="new-rule",
                                          tool_input={"file_path": str(self.book / rule)})
                    if order == "project first":
                        self.assertTrue(self.denied(self.before()), "project read admitted ahead of the rule in its batch")
                        self.assertEqual(request(), {})
                    else:
                        self.assertEqual(request(), {})
                        self.assertTrue(self.denied(self.before()), "project read admitted ahead of the rule in its batch")
                    self.assertTrue(self.denied(self.before("Skill", skill="knap")))

                    def outstanding(expected):
                        held = self.before()
                        self.assertTrue(self.denied(held))
                        self.assertIn("Pending: " + expected, held["hookSpecificOutput"]["permissionDecisionReason"])
                        state = self.state()
                        self.assertEqual((state["sealed"], state["generation"], state["requested"], len(self.receipts())),
                                         (False, generation, [rule], sealed_before))
                    # Requested but not delivered: neither the pending call nor a batch boundary is delivery.
                    self.batch()
                    outstanding(rule)
                    self.assertIn("not confirmed", self.confirm())
                    self.batch()
                    outstanding(rule)
                    self.read(rule)
                    self.assertTrue(self.denied(self.before()))
                    # Delivered, but further batches alone never close the selection.
                    for _ in range(2):
                        self.batch()
                        outstanding("selection confirmation")
                    self.assertIn(rule, self.confirm("confirmed"))
                    self.batch()
                    self.assertFalse(self.denied(self.before()))
                    receipt = self.receipts()[-1]
                    self.assertEqual((len(self.receipts()), receipt["generation"], receipt["selected"], receipt["confirmation"]),
                                     (sealed_before + 1, generation, [rule], "confirmed"))

    def test_confirmation_counts_only_as_the_last_startup_call(self):
        rule = "rules/20-code-posture.md"
        self.bootstrap()
        # Same batch as startup calls whose results the model has not seen: it confirms nothing.
        self.assertIn("not confirmed", self.confirm())
        self.batch()
        self.assertTrue(self.denied(self.before()))
        # A rule requested after the confirmation, in its batch or a later one, withdraws it.
        self.assertIn("selection for this request: confirmed", self.confirm())
        self.read(rule)
        self.batch()
        held = self.before()
        self.assertIn("Pending: selection confirmation", held["hookSpecificOutput"]["permissionDecisionReason"])
        self.confirm()
        self.batch()
        self.loader()
        self.batch()
        self.assertTrue(self.denied(self.before()))
        # A confirmation the host never ran (refused or failed) is not one.
        path = gate.confirmation(self.args.state_dir, self.sid)
        self.assertEqual(self.event("PreToolUse", tool_name="Read", tool_use_id="refused", tool_input={"file_path": str(path)}), {})
        self.batch()
        self.assertTrue(self.denied(self.before()))
        self.assertEqual((self.state()["sealed"], self.receipts()), (False, []))
        self.confirm()
        self.batch()
        self.assertFalse(self.denied(self.before()))
        self.assertEqual([r["selected"] for r in self.receipts()], [[rule]])
        # The status file carries paths only, never rule text.
        self.assertNotIn((self.book / rule).read_text().splitlines()[0], path.read_text())

    def test_requested_reference_that_disappears_stays_pending_by_name(self):
        # Regression: a requested reference that became unreadable before delivery was dropped from
        # the selection, so the next project call sealed without it.
        rule, reference = "rules/11-skill-routing.md", "rules/routing/motion.md"
        path = self.book / reference
        self.assertTrue(path.is_relative_to(Path(self.temp.name).resolve()), "disposable fixture only")
        saved = path.read_text()
        self.bootstrap()
        self.read(rule)
        self.batch()
        self.assertEqual(self.event("PreToolUse", tool_name="Read", tool_use_id="reference",
                                    tool_input={"file_path": str(path)}), {})
        path.unlink()

        def closed():
            for attempt in (self.before(), self.before("Skill", skill="knap"), self.before("Bash", command="ls")):
                self.assertTrue(self.denied(attempt), "work admitted without the requested reference")
                self.assertIn("Pending: " + reference, attempt["hookSpecificOutput"]["permissionDecisionReason"])
            stopped = self.event("Stop")
            self.assertEqual(stopped["decision"], "block")
            self.assertIn("Pending: " + reference, stopped["reason"])
            self.assertEqual((self.state()["sealed"], self.state()["requested"], self.receipts()),
                             (False, [rule, reference], []))
        for _ in range(2):
            self.batch()
            closed()
        # A read of the missing file returns nothing, and restoring it is not delivery either.
        self.assertEqual(self.event("PreToolUse", tool_name="Read", tool_use_id="gone",
                                    tool_input={"file_path": str(path)}), {})
        self.batch()
        closed()
        path.write_text(saved)
        self.batch()
        closed()
        self.assertIn("not confirmed", self.confirm())
        self.batch()
        closed()
        self.read(reference)
        self.batch()
        self.confirm()
        self.batch()
        self.assertFalse(self.denied(self.before()))
        self.assertEqual([r["selected"] for r in self.receipts()], [[rule, reference]])
        # The same holds after the seal: a selected path that goes missing is named, not waved through.
        path.unlink()
        lost = self.before()
        self.assertTrue(self.denied(lost))
        self.assertIn("Pending: " + reference, lost["hookSpecificOutput"]["permissionDecisionReason"])
        path.write_text(saved)
        self.assertFalse(self.denied(self.before()))

    def test_action_gated_rule_is_readable_as_the_first_action_after_verified_startup(self):
        # Regression: with startup verified, a just-in-time rule read was refused until an unrelated
        # call had sealed the checkpoint, so it could never be the first action.
        gated = "rules/02-attribution.md"
        self.bootstrap()
        self.read("rules/20-code-posture.md")
        self.batch()
        self.confirm()
        self.batch()
        self.assertEqual(self.receipts(), [])
        path = self.book / gated
        total = len(path.read_text().splitlines())
        values = {"tool_name": "Read", "tool_use_id": "just-in-time", "tool_input": {"file_path": str(path)}}
        self.assertEqual(self.event("PreToolUse", **values), {}, "just-in-time rule refused after verified startup")
        receipt, = self.receipts()
        self.assertEqual(receipt["trigger"], {"event": "PreToolUse", "tool": "Read", "tool_use_id": "just-in-time"})
        self.assertEqual(receipt["selected"], ["rules/20-code-posture.md"])
        self.assertNotIn(gated, receipt["required"])
        self.event("PostToolUse", **values, tool_response={"file": {
            "filePath": str(path), "content": path.read_text(), "startLine": 1, "numLines": total, "totalLines": total}})
        state = self.state()
        self.assertEqual((state["sealed"], state["selected"]), (True, ["rules/20-code-posture.md"]))
        self.assertEqual(state["reads"][gated], gate.digest(path))
        self.assertFalse(self.denied(self.before()))
        self.assertEqual(len(self.receipts()), 1)

    def test_action_gated_rule_stays_closed_while_startup_evidence_is_incomplete(self):
        gated = str(self.book / "rules/02-attribution.md")
        rule = "rules/20-code-posture.md"

        def early(expected):
            attempt = self.before(file_path=gated)
            self.assertTrue(self.denied(attempt))
            self.assertIn("Pending: " + expected, attempt["hookSpecificOutput"]["permissionDecisionReason"])
            self.assertFalse(self.state()["sealed"])
            self.assertNotIn("rules/02-attribution.md", self.state()["requested"])
        early("init-rulebook")
        self.bootstrap()
        early("a later turn")
        self.batch()
        self.event("PreToolUse", tool_name="Read", tool_use_id="selected", tool_input={"file_path": str(self.book / rule)})
        early(rule)
        self.batch()
        early(rule)
        self.read(rule, numLines=1)
        self.batch()
        early(rule)
        self.read(rule)
        self.batch()
        early("selection confirmation")
        self.assertEqual(self.receipts(), [])

    def test_explicit_completion_remains_supported_and_overrides_requested_reads(self):
        self.bootstrap()
        self.read("rules/20-code-posture.md")
        self.read("rules/22-environment.md", numLines=1)
        self.batch()
        self.assertTrue(self.denied(self.before()))
        result = self.complete("rules/20-code-posture.md")
        self.assertNotIn("sealed_by", json.loads(result.stdout))
        self.assertFalse(self.denied(self.before()))
        self.assertEqual(self.state()["selected"], ["rules/20-code-posture.md"])
        self.assertEqual(self.receipts(), [])

    def test_stop_continuation_is_bounded_without_opening_tools(self):
        self.assertEqual(self.event("Stop", stop_hook_active=False)["decision"], "block")
        self.assertFalse(self.event("Stop", stop_hook_active=True)["continue"])
        self.assertTrue(self.denied(self.before()))

    def test_malformed_hook_payloads_are_sanitized(self):
        for payload in ([], None, {"hook_event_name": "PreToolUse", "session_id": self.sid, "tool_input": []}):
            result = subprocess.run([*gate.prefix(self.args), "hook"], input=json.dumps(payload), capture_output=True, text=True)
            self.assertEqual(result.returncode, 2)
            self.assertNotIn("Traceback", result.stderr)


@unittest.skipIf(gate.fcntl is None, "Mac/POSIX hook adapter")
class CommandFreeBoundaryTests(unittest.TestCase):
    """The installed process boundary: one JSON callback in, a decision out, evidence on stderr."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name).resolve()
        self.book = root / "agents"
        shutil.copytree(ROOT / "agents/rules", self.book / "rules")
        shutil.copy2(ROOT / "agents/AGENTS.md", self.book / "AGENTS.md")
        skill = self.book / "skills/init-rulebook/SKILL.md"
        skill.parent.mkdir(parents=True)
        shutil.copy2(ROOT / "agents/skills/init-rulebook/SKILL.md", skill)
        self.state_dir = root / "state"
        self.command = [sys.executable, str(SCRIPT), "--rulebook", str(self.book), "--state-dir", str(self.state_dir), "hook"]
        self.rule = "rules/11-skill-routing.md"
        self.logged = []
        self.callback("SessionStart")
        self.callback("UserPromptSubmit", prompt_id="prompt", prompt="Use Knap. Do not run commands.")
        for name in gate.inventory(self.book)[1]:
            self.callback("InstructionsLoaded", file_path=str(self.book / name))

    def callback(self, kind, **values):
        result = subprocess.run(self.command, input=json.dumps({"hook_event_name": kind, "session_id": "native", **values}),
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.logged += [json.loads(line) for line in result.stderr.splitlines()]
        return json.loads(result.stdout)

    def tool(self, name, tool_id, values, response=None):
        decision = self.callback("PreToolUse", tool_name=name, tool_use_id=tool_id, tool_input=values)
        if response is not None and decision == {}:
            self.callback("PostToolUse", tool_name=name, tool_use_id=tool_id, tool_input=values, tool_response=response)
        return decision

    def read(self, name, **metadata):
        path = self.book / name
        lines = len(path.read_text().splitlines())
        return self.tool("Read", "read-" + name, {"file_path": str(path)}, {"file": {
            "filePath": str(path), "content": path.read_text().rstrip("\n"), "startLine": 1,
            "numLines": lines, "totalLines": lines, **metadata}})

    def loader(self):
        return self.tool("Skill", "loader", {"skill": "init-rulebook"}, {"success": True, "commandName": "init-rulebook"})

    def receipts(self):
        return [record for record in self.logged if record.get("rulebook_ready")]

    def confirm(self, tool_id="confirm"):
        locate = getattr(gate, "confirmation", None)
        if locate is None:
            self.fail("the hook supplies no selection confirmation step")
        path = locate(self.state_dir, "native")
        self.assertEqual(self.tool("Read", tool_id, {"file_path": str(path)}, {"file": {"filePath": str(path)}}), {})
        return path.read_text()

    def test_named_specialist_loads_after_verified_startup_without_any_command(self):
        # Fails on the command-only adapter: with every read delivered it still answered
        # "Pending: selection declaration", which only an assistant-issued Bash command could clear.
        self.assertEqual(self.loader(), {})
        self.assertEqual(self.read(self.rule), {})
        self.callback("PostToolBatch", tool_calls=[])
        self.assertIn(self.rule, self.confirm())
        self.callback("PostToolBatch", tool_calls=[])
        self.assertEqual(self.tool("Skill", "specialist", {"skill": "knap"}), {})
        receipt, = self.receipts()
        opened = [record["generation"] for record in self.logged if record.get("rulebook_checkpoint") == "open"]
        self.assertEqual((receipt["sealed_by"], receipt["session"], receipt["generation"], receipt["selected"]),
                         ("hook", "native", opened[-1], [self.rule]))
        self.assertEqual(receipt["trigger"], {"event": "PreToolUse", "tool": "Skill", "tool_use_id": "specialist"})
        self.assertEqual(self.callback("Stop", stop_hook_active=False), {})

    def test_specialist_and_project_access_stay_denied_on_incomplete_evidence(self):
        attempts = (("Skill", {"skill": "knap"}), ("Read", {"file_path": str(self.book.parent / "README.md")}),
                    ("Bash", {"command": "cat README.md"}))
        def closed(pending):
            for number, (name, values) in enumerate(attempts):
                output = self.tool(name, "attempt-%d" % number, values)["hookSpecificOutput"]
                self.assertEqual(output["permissionDecision"], "deny")
                self.assertIn("Pending: " + pending, output["permissionDecisionReason"])
            self.assertEqual(self.receipts(), [])
        closed("init-rulebook")
        self.callback("PostToolBatch", tool_calls=[])
        closed("init-rulebook")
        self.assertEqual(self.loader(), {})
        # Requested in this batch: the model has not seen the loader yet.
        closed("a later turn")
        self.callback("PostToolBatch", tool_calls=[])
        self.assertEqual(self.read(self.rule, numLines=3), {})
        self.callback("PostToolBatch", tool_calls=[])
        closed(self.rule)
        self.assertEqual(self.callback("Stop", stop_hook_active=False)["decision"], "block")
        self.assertEqual(self.read(self.rule), {})
        self.callback("PostToolBatch", tool_calls=[])
        closed("selection confirmation")
        self.confirm()
        self.callback("PostToolBatch", tool_calls=[])
        self.assertEqual(self.tool("Skill", "specialist", {"skill": "knap"}), {})
        self.assertEqual(len(self.receipts()), 1)

    def test_requested_reference_that_loses_read_permission_is_named_until_delivered(self):
        # Regression: a requested reference that still existed but could no longer be read made
        # PreToolUse and Stop fail with only the generic checkpoint message, naming no path.
        reference = "rules/routing/motion.md"
        path = self.book / reference
        self.assertTrue(path.is_relative_to(Path(self.temp.name).resolve()), "disposable fixture only")
        secret = path.read_text().splitlines()[0]
        self.assertTrue(secret.strip())
        self.assertEqual(self.loader(), {})
        self.assertEqual(self.read(self.rule), {})
        self.callback("PostToolBatch", tool_calls=[])
        self.assertEqual(self.tool("Read", "reference", {"file_path": str(path)}), {})
        mode = path.stat().st_mode
        path.chmod(0)
        self.addCleanup(path.chmod, mode)
        try:
            path.read_bytes()
        except PermissionError:
            pass
        else:
            self.skipTest("this account can read a mode-000 file, so the fixture cannot lose read permission")
        self.assertTrue(path.is_file())
        seen = []

        def raw(kind, **values):
            result = subprocess.run(self.command, input=json.dumps({"hook_event_name": kind, "session_id": "native", **values}),
                                    capture_output=True, text=True)
            seen.append(result.stdout + result.stderr)
            self.assertEqual(result.returncode, 0, "generic failure instead of a named path: " + result.stderr.strip())
            return json.loads(result.stdout)

        def closed():
            for name, values in (("Read", {"file_path": str(self.book.parent / "README.md")}), ("Skill", {"skill": "knap"})):
                output = raw("PreToolUse", tool_name=name, tool_use_id="held", tool_input=values)["hookSpecificOutput"]
                self.assertEqual(output["permissionDecision"], "deny")
                self.assertIn("Pending: " + reference, output["permissionDecisionReason"])
            stopped = raw("Stop", stop_hook_active=False)
            self.assertEqual(stopped["decision"], "block")
            self.assertIn("Pending: " + reference, stopped["reason"])
            state = json.loads(next(self.state_dir.glob("*.json")).read_text())
            self.assertEqual((state["sealed"], state["requested"]), (False, [self.rule, reference]))
            self.assertEqual(self.receipts(), [])
        for _ in range(2):
            raw("PostToolBatch", tool_calls=[])
            closed()
        status = self.confirm("too-early")
        self.assertIn("not confirmed", status)
        self.assertIn(reference, status)
        raw("PostToolBatch", tool_calls=[])
        closed()
        # Restoring permission is not delivery.
        path.chmod(mode)
        raw("PostToolBatch", tool_calls=[])
        closed()
        self.assertEqual(self.read(reference), {})
        self.callback("PostToolBatch", tool_calls=[])
        self.confirm()
        self.callback("PostToolBatch", tool_calls=[])
        self.assertEqual(self.tool("Read", "work", {"file_path": str(self.book.parent / "README.md")}), {})
        receipt, = self.receipts()
        self.assertEqual(receipt["selected"], [self.rule, reference])
        # Diagnostics and the status file carry the path, never the file's contents.
        self.assertNotIn(secret, "".join(seen) + status)


@unittest.skipIf(gate.fcntl is None, "Mac/POSIX hook adapter")
class HookInstallationTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("make"), "make is required")
    def test_partial_bootstrap_without_claude_defers_without_side_effects(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            shutil.copy2(ROOT / "Makefile", root / "Makefile")
            empty_path = root / "bin"
            empty_path.mkdir()
            result = subprocess.run([shutil.which("make"), "--no-print-directory", "restore-claude-rulebook", "claude-rulebook-check"],
                                    cwd=root, env={**os.environ, "PATH": str(empty_path)}, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("deferred", result.stdout)
            self.assertEqual(sorted(p.name for p in root.iterdir()), ["Makefile", "bin"])

    def test_version_probe_has_operational_timeout(self):
        args = SimpleNamespace(claude="claude", action="check")
        def hung(*args, **kwargs):
            self.assertGreater(kwargs.get("timeout", 0), 0)
            raise subprocess.TimeoutExpired(args[0], kwargs["timeout"])
        with mock.patch.object(gate.subprocess, "check_output", side_effect=hung):
            with self.assertRaises(subprocess.TimeoutExpired):
                gate.configure(args)

    def test_bootstrap_report_distinguishes_setup_from_deferral(self):
        source = (ROOT / "install.sh").read_text()
        report = source.split("COMPLETED_STAGES=()", 1)[1].split("prompt_yes_no()", 1)[0]
        stage = source.split("CURRENT_STAGE='Claude rulebook checkpoint'", 1)[1].split('echo ""', 1)[0]
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            make = root / "make"
            make.write_text("#!/bin/sh\nexit 0\n")
            make.chmod(0o755)
            script = ('set -euo pipefail\nBOOTSTRAP_SMOKE=0\nAPP_GROUPS=all\nDOTFILES=.\nCOMPLETED_STAGES=()'
                      + report + "CURRENT_STAGE='Claude rulebook checkpoint'" + stage)
            for present in (False, True):
                if present:
                    cli = root / "claude"
                    cli.write_text("#!/bin/sh\nexit 0\n")
                    cli.chmod(0o755)
                result = subprocess.run(["/bin/bash", "-c", script], env={**os.environ, "PATH": str(root)},
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual("DONE     Claude rulebook checkpoint setup" in result.stdout, present)
                self.assertEqual("DEFERRED Claude rulebook checkpoint" in result.stdout, not present)

    def test_merge_preserves_rtk_permissions_and_unrelated_hooks(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            settings = root / "settings.json"
            fake = root / "claude"
            fake.write_text('#!/bin/sh\nprintf "2.1.326 (Claude Code)\\n"\n')
            fake.chmod(0o755)
            rtk = {"matcher": "Bash", "hooks": [{"type": "command", "command": "rtk hook claude"}]}
            original = {"theme": "dark", "permissions": {"allow": ["Read"]},
                        "hooks": {"PreToolUse": [rtk], "Notification": [{"hooks": []}]}}
            settings.write_text(json.dumps(original))
            command = [sys.executable, str(SCRIPT), "restore", "--settings", str(settings), "--claude", str(fake)]
            subprocess.run(command, check=True, capture_output=True)
            current = json.loads(settings.read_text())
            self.assertEqual(current["permissions"], original["permissions"])
            self.assertEqual(current["hooks"]["PreToolUse"][0], rtk)
            self.assertEqual(current["hooks"]["Notification"], original["hooks"]["Notification"])
            gate_hook = current["hooks"]["PreToolUse"][1]["hooks"][0]
            self.assertEqual(gate_hook["onFailure"], "block")
            self.assertEqual(set(current["hooks"]) - {"Notification"}, set(gate.EVENTS))
            # The batch boundary takes no matcher and need not fail closed: without it nothing seals.
            self.assertEqual(current["hooks"]["PostToolBatch"],
                             [{"hooks": [{k: v for k, v in gate_hook.items() if k != "onFailure"}]}])
            stale = {**current, "hooks": {k: v for k, v in current["hooks"].items() if k != "PostToolBatch"}}
            settings.write_text(json.dumps(stale))
            drift = subprocess.run([sys.executable, str(SCRIPT), "check", "--settings", str(settings),
                                    "--claude", str(fake)], capture_output=True)
            self.assertEqual(drift.returncode, 2)
            subprocess.run(command, check=True, capture_output=True)
            stamp = settings.stat().st_mtime_ns
            subprocess.run(command, check=True, capture_output=True)
            self.assertEqual(settings.stat().st_mtime_ns, stamp)
            subprocess.run([sys.executable, str(SCRIPT), "check", "--settings", str(settings),
                            "--claude", str(fake)], check=True, capture_output=True)
            fake.write_text('#!/bin/sh\nprintf "2.1.325\\n"\n')
            result = subprocess.run(command, capture_output=True)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(settings.stat().st_mtime_ns, stamp)

    def test_mac_hooks_do_not_depend_on_a_versioned_python(self):
        args = SimpleNamespace(rulebook=Path("/book"), state_dir=Path("/state"))
        with mock.patch.object(gate.sys, "platform", "darwin"), \
                mock.patch.object(gate.sys, "executable", "/opt/homebrew/opt/python@3.15/bin/python3.15"), \
                mock.patch.object(gate.subprocess, "run") as run:
            result = gate.definition(args)
            commands = {hook["command"] for groups in result.values() for group in groups for hook in group["hooks"]}
            self.assertEqual({shlex.split(command)[0] for command in commands}, {"/usr/bin/python3"})
            run.side_effect = FileNotFoundError
            with self.assertRaisesRegex(ValueError, "xcode-select --install"):
                gate.definition(args)


class StartupTraceTests(unittest.TestCase):
    @unittest.skipIf(gate.fcntl is None, "Mac/POSIX hook adapter")
    def test_eventual_or_fabricated_evidence_cannot_pass(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td).resolve()
            book = root / "agents"
            shutil.copytree(ROOT / "agents/rules", book / "rules")
            shutil.copy2(ROOT / "agents/AGENTS.md", book / "AGENTS.md")
            skill = book / "skills/init-rulebook/SKILL.md"
            skill.parent.mkdir(parents=True)
            shutil.copy2(ROOT / "agents/skills/init-rulebook/SKILL.md", skill)
            name = "rules/20-code-posture.md"
            path = book / name
            source = root / "src/Menu.tsx"
            generation = "fixture-generation"
            command = shlex.join([sys.executable, str(SCRIPT), "--rulebook", str(book), "--state-dir", str(root / "state"),
                                  "complete", "--session", "s", "--generation", generation, "--rules", name])
            def pair(id, tool, args, response, error=False):
                return [{"type": "assistant", "message": {"content": [{"type": "tool_use", "id": id, "name": tool, "input": args}]}},
                        {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": id, "is_error": error}]}, "tool_use_result": response}]
            init = [{"type": "system", "subtype": "init", "cwd": str(root), "session_id": "s"}]
            loader_call = pair("init", "Skill", {"skill": "init-rulebook"}, {"success": True})
            loader = loader_call + [{"type": "user", "message": {"content": [{"type": "text", "text": skill.read_text()}]}}]
            def file_read(id, relative):
                file = book / relative
                total = len(file.read_text().splitlines())
                return pair(id, "Read", {"file_path": str(file)}, {"file": {
                    "filePath": str(file), "content": file.read_text(), "startLine": 1, "numLines": total, "totalLines": total}})
            read = file_read("read", name)
            _, base = gate.inventory(book)
            needed = base + [name]
            receipt = {"rulebook_ready": True, "rulebook": str(book), "session": "s", "generation": generation,
                       "selected": [name], "required": needed, "loader_sha256": gate.digest(skill),
                       "evidence": {n: {"sha256": gate.digest(book / n), "source": "Read" if n == name else "InstructionsLoaded"} for n in needed}}
            checkpoint = pair("checkpoint", "Bash", {"command": command}, {"stdout": json.dumps(receipt)})
            work = pair("work", "Read", {"file_path": str(source)}, {})
            end = [{"type": "result", "subtype": "success", "is_error": False}]
            trace = root / "trace.jsonl"
            def grade(events):
                trace.write_text("\n".join(json.dumps(e) for e in events) + "\n")
                return checker.grade(trace, book, root, [name], state_dir=root / "state")
            def clone(value):
                return json.loads(json.dumps(value))
            self.assertTrue(grade(init + loader + read + checkpoint + work + end)["pass"])
            late = file_read("late", name)
            self.assertTrue(grade(init + loader + read + checkpoint + work + late + end)["pass"], "a later reread must not erase earlier proof")
            second = file_read("second", "AGENTS.md")
            batched = clone(read[1])
            batched.pop("tool_use_result")
            batched["message"]["content"] += second[1]["message"]["content"]
            for block, relative in zip(batched["message"]["content"], [name, "AGENTS.md"]):
                block["content"] = "\n".join(f"{i}\t{line}" for i, line in enumerate((book / relative).read_text().splitlines(), 1))
            self.assertTrue(grade(init + loader + read[:1] + second[:1] + [batched] + checkpoint + work + end)["pass"], "batched complete Read results")
            for text in ("1\ttruncated", batched["message"]["content"][0]["content"].replace("1\t", "2\t", 1)):
                bad = clone(batched)
                bad["message"]["content"][0]["content"] = text
                self.assertFalse(grade(init + loader + read[:1] + second[:1] + [bad] + checkpoint + work + end)["pass"])
            other_python = root / "python3.99"
            other_python.symlink_to(sys.executable)
            other = clone(checkpoint)
            other[0]["message"]["content"][0]["input"]["command"] = command.replace(shlex.quote(sys.executable), shlex.quote(str(other_python)), 1)
            other_receipt = clone(receipt)
            other_receipt["python"] = str(other_python)
            other[1]["tool_use_result"]["stdout"] = json.dumps(other_receipt)
            # Simulate grading from another Python installation (not a symlink).
            with mock.patch.object(checker.sys, "executable", "/different/python3"):
                self.assertTrue(grade(init + loader + read + other + work + end)["pass"])
            # Stream-json may interleave next-tool requests with prior results.
            # Reads still must finish before the checkpoint is requested.
            self.assertTrue(grade(init + loader + read + checkpoint[:1] + work[:1]
                                  + checkpoint[1:] + work[1:] + end)["pass"])
            self.assertFalse(grade(init + loader + work + read + checkpoint + end)["pass"])
            self.assertFalse(grade(init + loader_call + read + checkpoint + work + end)["pass"])
            for mutation in ("partial", "content"):
                bad = clone(read)
                if mutation == "partial":
                    bad[1]["tool_use_result"]["file"]["numLines"] = 1
                else:
                    bad[1]["tool_use_result"]["file"]["content"] = "wrong bytes"
                self.assertFalse(grade(init + loader + bad + checkpoint + work + end)["pass"])
            for mutation in ("base", "hash", "python", "failed", "shell", "unrelated", "state-dir"):
                bad = clone(checkpoint)
                if mutation in ("base", "hash", "python"):
                    body = clone(receipt)
                    if mutation == "base":
                        del body["evidence"][base[0]]
                    elif mutation == "hash":
                        body["evidence"][base[0]]["sha256"] = "wrong"
                    else:
                        body["python"] = "/wrong/python3"
                    bad[1]["tool_use_result"]["stdout"] = json.dumps(body)
                elif mutation == "failed":
                    bad[1]["message"]["content"][0]["is_error"] = True
                elif mutation == "shell":
                    bad[0]["message"]["content"][0]["input"]["command"] += "; echo forged"
                elif mutation == "state-dir":
                    bad[0]["message"]["content"][0]["input"]["command"] = command.replace(str(root / "state"), str(root / "other-state"))
                else:
                    bad[0]["message"]["content"][0]["input"]["command"] = shlex.join([sys.executable, str(SCRIPT), "--help", "complete"])
                self.assertFalse(grade(init + loader + read + bad + work + end)["pass"], mutation)
            early_gate = file_read("gate", "rules/02-attribution.md")
            self.assertFalse(grade(init + loader + early_gate + read + checkpoint + work + end)["pass"])
            if (book / "rules/02-ATTRIBUTION.md").is_file():
                # A case-insensitive volume reaches the same gate by another spelling.
                cased_gate = file_read("cased-gate", "rules/02-ATTRIBUTION.md")
                self.assertFalse(grade(init + loader + cased_gate + read + checkpoint + work + end)["pass"],
                                 "a differently cased gate read passed as a startup read")
            blocked = pair("blocked", "Read", {"file_path": str(source)}, {}, error=True)
            self.assertTrue(grade(init + loader + blocked + read + checkpoint + work + end)["pass"])

    @unittest.skipIf(gate.fcntl is None, "Mac/POSIX hook adapter")
    def test_command_free_trace_needs_the_adapters_bound_and_ordered_seal(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td).resolve()
            book = root / "agents"
            shutil.copytree(ROOT / "agents/rules", book / "rules")
            shutil.copy2(ROOT / "agents/AGENTS.md", book / "AGENTS.md")
            skill = book / "skills/init-rulebook/SKILL.md"
            skill.parent.mkdir(parents=True)
            shutil.copy2(ROOT / "agents/skills/init-rulebook/SKILL.md", skill)
            name = "rules/11-skill-routing.md"
            total = len((book / name).read_text().splitlines())
            file = {"filePath": str(book / name), "content": (book / name).read_text(), "startLine": 1,
                    "numLines": total, "totalLines": total}
            # Drive the real adapter so the graded receipt is the one a host callback would log.
            args = SimpleNamespace(rulebook=book, state_dir=root / "state")
            records = []
            def host(kind, **values):
                return gate.hook(args, {"hook_event_name": kind, "session_id": "s", **values}, records.append)
            host("SessionStart")
            for path in gate.inventory(book)[1]:
                host("InstructionsLoaded", file_path=str(book / path))
            host("PreToolUse", tool_name="Skill", tool_use_id="init", tool_input={"skill": "init-rulebook"})
            host("PostToolUse", tool_name="Skill", tool_use_id="init", tool_input={"skill": "init-rulebook"},
                 tool_response={"success": True, "commandName": "init-rulebook"})
            host("PreToolUse", tool_name="Read", tool_use_id="read", tool_input={"file_path": str(book / name)})
            host("PostToolUse", tool_name="Read", tool_use_id="read", tool_input={"file_path": str(book / name)},
                 tool_response={"file": file})
            host("PostToolBatch", tool_calls=[])
            step = {"tool_name": "Read", "tool_use_id": "confirm", "tool_input": {"file_path": str(gate.confirmation(root / "state", "s"))}}
            host("PreToolUse", **step)
            host("PostToolUse", **step, tool_response={"file": {"filePath": step["tool_input"]["file_path"]}})
            host("PostToolBatch", tool_calls=[])
            self.assertEqual(host("PreToolUse", tool_name="Skill", tool_use_id="work", tool_input={"skill": "knap"}), {})
            announcement, receipt = records
            self.assertEqual((receipt["selected"], receipt["confirmation"]), ([name], "confirm"))

            def pair(id, tool, values, response, error=False):
                return [{"type": "assistant", "message": {"content": [{"type": "tool_use", "id": id, "name": tool, "input": values}]}},
                        {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": id, "is_error": error}]}, "tool_use_result": response}]
            def callback(event, *logged, channel="stderr", exit_code=0):
                return [{"type": "system", "subtype": "hook_response", "hook_event": event, "exit_code": exit_code,
                         "outcome": "success" if exit_code == 0 else "error", "stdout": "{}\n", "stderr": "",
                         channel: "\n".join(json.dumps(record) for record in logged)}]
            def clone(value, **changes):
                return {**json.loads(json.dumps(value)), **changes}
            init = [{"type": "system", "subtype": "init", "cwd": str(root), "session_id": "s"}]
            opened = callback("SessionStart", announcement)
            loader_call = pair("init", "Skill", {"skill": "init-rulebook"}, {"success": True})
            loader = loader_call + [{"type": "user", "message": {"content": [{"type": "text", "text": skill.read_text()}]}}]
            read = pair("read", "Read", {"file_path": str(book / name)}, {"file": file})
            work = pair("work", "Skill", {"skill": "knap"}, {"success": True})
            seal = callback("PreToolUse", receipt)
            end = [{"type": "result", "subtype": "success", "is_error": False}]
            trace = root / "trace.jsonl"
            def grade(events):
                trace.write_text("\n".join(json.dumps(e) for e in events) + "\n")
                return checker.grade(trace, book, root, [name], owner="knap", state_dir=root / "state")
            confirm = pair("confirm", "Read", step["tool_input"], {"file": {"filePath": step["tool_input"]["file_path"]}})
            ready = opened + init + loader + read + confirm
            result = grade(ready + work[:1] + seal + work[1:] + end)
            self.assertTrue(result["pass"], result)
            self.assertEqual(result["checkpoint_sources"], ["hook"])
            stopped = clone(receipt, trigger={"event": "Stop"})
            del stopped["confirmation"]
            answered = grade(opened + init + loader + read + callback("Stop", stopped) + end)
            self.assertEqual((answered["checkpoint_before_work"], answered["undeclared_required"]), (True, []))
            bad_hash = clone(receipt)
            bad_hash["evidence"][name]["sha256"] = "wrong"
            no_base = clone(receipt)
            del no_base["evidence"]["AGENTS.md"]
            unconfirmed = clone(receipt)
            del unconfirmed["confirmation"]
            forged = pair("forged", "Bash", {"command": "echo receipt"}, {"stdout": json.dumps(receipt)})
            refused = pair("confirm", "Read", step["tool_input"], {}, error=True)
            failures = {
                "sealed after the task tool returned": ready + work + seal + end,
                "stop seal after task work": ready + work + callback("Stop", stopped) + end,
                "no opened generation": init + loader + read + confirm + work[:1] + seal + work[1:] + end,
                "other generation": ready + work[:1]
                    + callback("PreToolUse", clone(receipt, generation="other")) + work[1:] + end,
                "superseded by a later prompt": ready
                    + callback("UserPromptSubmit", clone(announcement, generation="later")) + work[:1] + seal + work[1:] + end,
                "other session": ready + work[:1]
                    + callback("PreToolUse", clone(receipt, session="other")) + work[1:] + end,
                "stale hash": ready + work[:1] + callback("PreToolUse", bad_hash) + work[1:] + end,
                "missing base evidence": ready + work[:1] + callback("PreToolUse", no_base) + work[1:] + end,
                "read delivered after the seal": opened + init + loader + confirm + work[:1] + seal + work[1:] + read + end,
                "loader invoked but never delivered": opened + init + loader_call + read + confirm + work[:1] + seal + work[1:] + end,
                "receipt from another callback": ready + work[:1]
                    + callback("PostToolUse", receipt) + work[1:] + end,
                "failed callback": ready + work[:1]
                    + callback("PreToolUse", receipt, exit_code=2) + work[1:] + end,
                "receipt on stdout": ready + work[:1]
                    + callback("PreToolUse", receipt, channel="stdout") + work[1:] + end,
                "unknown trigger": ready + work[:1]
                    + callback("PreToolUse", clone(receipt, trigger={**receipt["trigger"], "tool_use_id": "ghost"})) + work[1:] + end,
                "bootstrap trigger": ready + work[:1]
                    + callback("PreToolUse", clone(receipt, trigger={**receipt["trigger"], "tool_use_id": "read"})) + work[1:] + end,
                "confirmation as trigger": ready + work[:1]
                    + callback("PreToolUse", clone(receipt, trigger={**receipt["trigger"], "tool_use_id": "confirm"})) + work[1:] + end,
                "receipt printed by the assistant": ready + forged + work + end,
                "no seal at all": ready + work + end,
                "no confirmation in the trace": opened + init + loader + read + work[:1] + seal + work[1:] + end,
                "receipt cites no confirmation": ready + work[:1] + callback("PreToolUse", unconfirmed) + work[1:] + end,
                "another read cited as confirmation": ready + work[:1]
                    + callback("PreToolUse", clone(receipt, confirmation="read")) + work[1:] + end,
                "confirmation requested before the rule was delivered": opened + init + loader + confirm + read + work[:1] + seal + work[1:] + end,
                "confirmation refused": opened + init + loader + read + refused + work[:1] + seal + work[1:] + end,
                "confirmation returned after the seal": opened + init + loader + read + confirm[:1] + work[:1] + seal + confirm[1:] + work[1:] + end,
            }
            for reason, events in failures.items():
                with self.subTest(reason=reason):
                    outcome = grade(events)
                    self.assertFalse(outcome["checkpoint_before_work"], reason)
                    self.assertFalse(outcome["pass"], reason)


class UnsupportedPlatformTests(unittest.TestCase):
    """An unsupported adapter must leave settings and checkpoint storage alone."""

    def test_configure_refuses_without_posix_locking_before_client_lookup(self):
        with mock.patch.object(gate, "fcntl", None):
            with mock.patch.object(gate.shutil, "which", side_effect=AssertionError("client lookup")):
                for action in ("restore", "check"):
                    with self.subTest(action=action), self.assertRaisesRegex(ValueError, "not installed on Windows"):
                        gate.configure(SimpleNamespace(action=action))

    def test_session_refuses_without_creating_state(self):
        with tempfile.TemporaryDirectory() as temp:
            state = Path(temp) / "state"
            with mock.patch.object(gate, "fcntl", None):
                with self.assertRaisesRegex(ValueError, "requires POSIX file locking"):
                    with gate.session(SimpleNamespace(state_dir=state), "fixture"):
                        self.fail("unsupported session opened")
            self.assertFalse(state.exists())

    @unittest.skipUnless(gate.fcntl is None, "native unsupported-platform CLI")
    def test_native_cli_preserves_settings_and_does_not_create_state(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            settings = root / "settings.json"
            original = b'{"fixture":"preserve","hooks":{}}\n'
            settings.write_bytes(original)
            for action in ("restore", "check"):
                with self.subTest(action=action):
                    result = subprocess.run(
                        [sys.executable, "-B", str(SCRIPT), action,
                         "--settings", str(settings), "--state-dir", str(root / "state")],
                        capture_output=True, text=True, timeout=10)
                    self.assertEqual(result.returncode, 2)
                    self.assertIn("Rulebook checkpoint failed", result.stderr)
                    self.assertEqual(settings.read_bytes(), original)
                    self.assertFalse((root / "state").exists())


if __name__ == "__main__":
    unittest.main()
