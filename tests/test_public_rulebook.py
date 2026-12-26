"""Fail-closed public rulebook fixture for index and nested routing drift."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
BASH = (str(Path(os.environ.get('ProgramFiles', 'C:/Program Files')) / 'Git/bin/bash.exe')
        if os.name == 'nt' else 'bash')


class TerminalIntegrationFixture(unittest.TestCase):
    def run_fixture(self, parent, *args):
        fixture = ROOT / 'scripts/test-agent-terminal-integration.sh'
        return subprocess.run([BASH, *args, fixture.as_posix()],
                              env={**os.environ, 'TMPDIR': parent.as_posix()},
                              capture_output=True, text=True, encoding='utf-8')

    def test_profile_temp_directory_is_supported_and_cleaned(self):
        with tempfile.TemporaryDirectory(dir=ROOT, prefix='runner temp ') as temp:
            parent = Path(temp)
            result = self.run_fixture(parent)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(list(parent.iterdir()), [])

    def test_unexpected_fixture_parent_is_refused_before_cleanup(self):
        with tempfile.TemporaryDirectory() as temp:
            parent = Path(temp) / 'expected'
            parent.mkdir()
            other = Path(temp) / 'agent-terminal-integration.abc123'
            other.mkdir()
            script = 'other=$1; mktemp() { echo "$other"; }; source "$2"'
            result = self.run_fixture(parent, '-c', script, 'bash', other.as_posix())
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('refusing unsafe fixture path', result.stderr)
            self.assertTrue(other.is_dir())


class PublicRulebookAudit(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='public-rulebook-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        shutil.copytree(ROOT / 'agents', self.root / 'agents')
        (self.root / 'scripts').mkdir()
        (self.root / 'config').mkdir()
        shutil.copy2(ROOT / 'config/skills-refresh-holds.json', self.root / 'config/skills-refresh-holds.json')
        shutil.copy2(ROOT / 'scripts/audit-rules.sh', self.root / 'scripts/audit-rules.sh')
        shutil.copy2(ROOT / 'scripts/check-skill-installation.py',
                     self.root / 'scripts/check-skill-installation.py')
        shutil.copy2(ROOT / 'scripts/skill_holds.py', self.root / 'scripts/skill_holds.py')
        shutil.copy2(ROOT / 'scripts/skill_lock_names.py', self.root / 'scripts/skill_lock_names.py')
        shutil.copy2(ROOT / 'scripts/test-agent-terminal-integration.sh',
                     self.root / 'scripts/test-agent-terminal-integration.sh')

    def audit(self):
        return subprocess.run([BASH, (self.root / 'scripts/audit-rules.sh').as_posix()],
                              env={**os.environ, 'DOTFILES': self.root.as_posix()},
                              capture_output=True, text=True, encoding='utf-8')

    def test_duplicate_index_entry_fails(self):
        index = self.root / 'agents/AGENTS.md'
        text = index.read_text(encoding='utf-8')
        entry = '- [Core principles](./rules/00-core.md)'
        self.assertIn(entry, text)
        index.write_bytes(text.replace(entry, entry + '\n' + entry, 1).encode('utf-8'))
        result = self.audit()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('duplicate top-level rule', result.stderr)

    def test_unlinked_nested_route_fails(self):
        route = self.root / 'agents/rules/routing/forgotten.md'
        route.write_bytes(b'# Fixture\n')
        result = self.audit()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('unlinked reference', result.stderr)

    def test_always_on_membership_and_routing_trigger(self):
        index = (self.root / 'agents/AGENTS.md').read_text(encoding='utf-8')
        always_on = index.split('## Always on', 1)[1].split('## Action-gated', 1)[0]
        for name in ('00-core.md', '01-authorization.md', '03-worktree-hygiene.md',
                     '12-skill-owners.md', '99-anti-patterns.md'):
            self.assertIn(name, always_on)
        self.assertEqual(always_on.count('./rules/'), 5)
        for name in ('10-design-posture.md', '11-skill-routing.md'):
            self.assertNotIn(name, always_on)
        trigger = ('Activate for rule 12 selections, overlapping or named skill choices, '
                   'and cross-skill references')
        self.assertIn('## ' + trigger, index)
        router = (self.root / 'agents/rules/11-skill-routing.md').read_text(encoding='utf-8')
        self.assertTrue(router.splitlines()[2].startswith(trigger))

    def test_absent_skill_owner_fails(self):
        owners = self.root / 'agents/rules/12-skill-owners.md'
        text = owners.read_text(encoding='utf-8')
        self.assertIn('`diagnosing-bugs`', text)
        owners.write_bytes(text.replace('`diagnosing-bugs`', '`missing-owner`', 1).encode('utf-8'))
        result = self.audit()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('skill router names unavailable, non-retired skill: missing-owner', result.stderr)

    def test_motion_routing_distinguishes_full_reviews_and_standalone_work(self):
        routing = self.root / 'agents/rules/routing'
        interface_review = (routing / 'interface/review.md').read_text(encoding='utf-8')
        motion = (routing / 'motion.md').read_text(encoding='utf-8')
        self.assertIn(
            '| Motion pass within a `better-interface` review | `better-motion` |',
            interface_review,
        )
        self.assertIn('Use `better-motion` for routine standalone web motion', motion)
        self.assertIn('Keep `ui-animation` available as a compatibility and specialist reference', motion)
        self.assertNotIn('Use `ui-animation` by default for standalone web motion', motion)

    def test_task_trigger_groups_keep_setup_preview_and_review_distinct(self):
        index = (self.root / 'agents/AGENTS.md').read_text(encoding='utf-8')
        groups = {}
        for heading, body in re.findall(r'^## ([^\n]+)\n(.*?)(?=^## |\Z)', index, re.M | re.S):
            for rule in re.findall(r'\(\./rules/([^/)]+\.md)\)', body):
                groups[rule] = heading
        self.assertNotEqual(groups['20-code-posture.md'], groups['22-environment.md'])
        for task in ('debugging', 'refactoring'):
            self.assertIn(task, groups['20-code-posture.md'])
        for task in ('package', 'runtime', 'dependency', 'setup'):
            self.assertIn(task, groups['22-environment.md'])
        self.assertIn('previews', groups['21-web-stack.md'])
        self.assertNotIn('previews', groups['24-frontend-verification.md'])
        for task in ('review', 'verification'):
            self.assertIn(task, groups['24-frontend-verification.md'])
        self.assertNotIn('repo', groups['25-tech-stack-discovery.md'])

    def test_task_trigger_declaration_drift_fails(self):
        baseline = self.audit()
        self.assertEqual(baseline.returncode, 0, baseline.stdout + baseline.stderr)
        for name in ('20-code-posture.md', '21-web-stack.md', '22-environment.md',
                     '24-frontend-verification.md', '25-tech-stack-discovery.md'):
            with self.subTest(rule=name):
                path = self.root / 'agents/rules' / name
                original = path.read_bytes()
                changed = re.sub(r'^Activate .+$', 'Activate whenever a repository exists.',
                                 original.decode('utf-8'), count=1, flags=re.M)
                path.write_bytes(changed.encode('utf-8'))
                try:
                    result = self.audit()
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(f'{name} task trigger differs', result.stderr)
                finally:
                    path.write_bytes(original)

    def test_terminal_fixture_runs_before_audit_success(self):
        fixture = self.root / 'scripts/test-agent-terminal-integration.sh'
        fixture.write_bytes(b'#!/bin/bash\nprintf "terminal fixture completed\\n"\n')
        result = self.audit()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('terminal fixture completed', result.stdout)
        self.assertLess(result.stdout.index('terminal fixture completed'),
                        result.stdout.index('rulebook in sync'))

    def test_terminal_fixture_failure_blocks_audit_success(self):
        fixture = self.root / 'scripts/test-agent-terminal-integration.sh'
        fixture.write_bytes(b'#!/bin/bash\necho "terminal fixture failed" >&2\nexit 27\n')
        result = self.audit()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('terminal fixture failed', result.stderr)
        self.assertNotIn('rulebook in sync', result.stdout)

    def test_loader_audit_ignores_finder_metadata_and_rejects_local_edits(self):
        loader = self.root / 'agents/skills/init-rulebook'
        (loader / '.DS_Store').write_bytes(b'fixture')
        baseline = self.audit()
        self.assertEqual(baseline.returncode, 0, baseline.stdout + baseline.stderr)

        prompt = loader / 'SKILL.md'
        prompt.write_bytes(prompt.read_bytes() + b'\nLocal edit.\n')
        result = self.audit()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('vendored tree must match its locked source snapshot or approved refresh hold', result.stderr)


    def test_startup_owner_and_host_dispatcher_preserve_selective_load(self) -> None:
        rules = ROOT / "agents/rules"
        audit = (ROOT / "scripts/audit-rules.sh").read_text()

        def rule_budget(name):
            return int(re.search(r"^" + name + r"=(\d+)$", audit, re.M).group(1))

        owners = (rules / "12-skill-owners.md").read_text()
        self.assertIn("UI direction: `frontend-design`. Build: `impeccable`", owners)
        self.assertIn("Web motion: `better-motion`", owners)
        host = (rules / "04-host-tooling.md").read_text()
        children = []
        for reference in ("browser", "nimbalyst", "processes", "reports"):
            self.assertIn(f"(host-tooling/{reference}.md)", host)
            children.append((rules / "host-tooling" / f"{reference}.md").read_text())
        self.assertLess(len(host.split()) + len(children[0].split()),
                        rule_budget("HOST_TOOLING_PREVIOUS"))
        self.assertLess(len(host.split()) + sum(len(child.split()) for child in children),
                        rule_budget("HOST_TOOLING_PREVIOUS"))
        self.assertIn("Keep the Chromium sandbox enabled", children[0])
        self.assertIn("Never close the user's existing browser windows", children[0])
        self.assertIn("Only stop processes you can identify as started by this task", children[2])
        self.assertIn("Keep generated reports outside the source repo", children[3])
        loader = (ROOT / "agents/skills/init-rulebook/SKILL.md").read_text()
        self.assertLess(len(loader.split()), rule_budget("INIT_LOADER_PREVIOUS"))
        self.assertIn("Startup needs only this entrypoint", loader)
        self.assertIn("read each one only immediately before the matching operation", loader)
        self.assertIn("Pre-compaction text, summaries and imports do not count", loader)

        shared = json.loads((ROOT / "config/claude/settings.json").read_text())["skillOverrides"]
        self.assertEqual(shared["top-design"], "name-only")
        self.assertEqual(shared["apple-design"], "name-only")

    def test_design_specialists_follow_requested_artifact_and_runtime(self) -> None:
        rules = ROOT / "agents/rules"
        routing = rules / "routing"
        review = (routing / "interface/review.md").read_text()
        frontend = (routing / "frontend-specialists.md").read_text()
        artifacts = (routing / "artifacts.md").read_text()
        system = (routing / "design-system.md").read_text()
        motion = (routing / "motion.md").read_text()
        dispatcher = (routing / "design-interface.md").read_text()
        for text, required in (
            (dispatcher, "narrow domain correction or polish"),
            (review, "[scope-resolution](../../../skills/interface-review/scope-resolution.md)"),
            (review, "[removed-signals](../../../skills/interface-review/removed-signals.md)"),
            (review, "scope, consumers, removed lines and Introduced/Regression/Pre-existing classification"),
            (review, "Continue directly to consolidation with `better-interface`"),
            (review, "| Explicit Vercel compliance | `web-design-guidelines` |"),
            (review, "| Requested Agentation annotations | `agentation-self-driving` |"),
            (review, "Close only task-owned browser sessions"),
            (frontend, "existing @fluid projects or explicit Fluid Functionalism requests"),
            (frontend, "| Requested Agentation toolbar setup | `agentation` |"),
            (frontend, "useContext and forwardRef remain supported"),
            (frontend, "Tailwind v4 migration does not require a React 19 migration"),
            (artifacts, "| Stage synthetic product UI, cursor walkthroughs, or hero/feature illustrations | `stageshow` |"),
            (artifacts, "| Create an interactive Hairline isometric illustration | `hairline-create` |"),
            (artifacts, "| Rebuild a supplied SVG into a Hairline figure | `hairline-adopt` |"),
            (artifacts, "[typographic-poster-design](../../skills/creative/typographic-poster-design/SKILL.md)"),
            (system, "| Explicit code↔Figma token synchronization/drift | `sync-figma-token`"),
            (system, "tailwind.config guidance applies to compatible legacy configurations"),
            (motion, "Motion 14.2+ can accelerate independent transforms"),
            (motion, "check which animations getAnimations() actually exposes"),
            (motion, "| Build or fix web drag, swipe, drawer, sheet or hold gestures | `gestures`. Keep the project's drawer or sheet primitive."),
            (motion, "may use the `better-motion` [drag recipes](../../skills/better-motion/drag.md)"),
            (motion, "| Identify or remove unnecessary motion | `remove-animations`. Preserve task feedback and documented motion decisions. Edit only when removal is requested. |"),
            (motion, "| Reverse-engineer motion, fit curves, or build gestures for older browsers or Motion versions | `ui-animation` |"),
            ((rules / "11-skill-routing.md").read_text(), "`vocabulary`. Motion terms use `animation-vocabulary`"),
            ((rules / "11-skill-routing.md").read_text(), "For explicitly requested user-only skills absent from the native list, read installed SKILL.md as reference where permitted."),
            ((routing / "interface/creative.md").read_text(), "Load Taste subskills on demand"),
        ):
            with self.subTest(required=required):
                self.assertIn(required, " ".join(text.split()))

        implementation = (routing / "interface/implementation.md").read_text()
        for text, required in (
            (motion, "| Coordinate multi-element motion, staggers, sequences, crossfades, or rich state swaps | `choreograph` |"),
            (motion, "| Diagnose dropped frames, stutter, compositing, or animation performance | `animation-performance`."),
            (motion, "| Test or fix animation reversals, rapid toggles, and interrupted gestures | `interrupt-ui` |"),
            (review, "| Named worst-case screen data toggle | `break-ui` |"),
            (system, "| Capture session design corrections as project rules or checks | `learn-taste` — explicit invocation only |"),
            (frontend, "| Diagnose or fix layout shifts during loading or after interaction | `fix-layout-shift` |"),
            (artifacts, "| Find cross-domain visual inspiration and build a source-linked moodboard | `find-references` |"),
            (artifacts, "| Explore existing production components and their variants in a pan-and-zoom canvas | `component-canvas` |"),
            (artifacts, "| Frame an actual screenshot, recording, or live mockup in measured device hardware | `device-frames` |"),
            (system, "| Reconstruct a standalone DESIGN.md from a product repository or public website | `create-design-md` |"),
            (implementation, "Authorized Figma or image: `build-design`, map tokens, verify states."),
            (implementation, "Figma source reads use the host design-to-code workflow."),
        ):
            with self.subTest(required=required):
                self.assertIn(required, " ".join(text.split()))

        settings = json.loads((ROOT / "config/claude/settings.json").read_text())
        for skill in ("agentation-self-driving", "fluid-functionalism", "stageshow",
                      "vocabulary", "web-design-guidelines", "ui-animation", "break-ui",
                      "build-design", "create-design-md"):
            self.assertEqual(settings["skillOverrides"][skill], "name-only")

        host = (rules / "host-tooling/browser.md").read_text()
        web = (rules / "21-web-stack.md").read_text()
        self.assertIn("use host browser tooling", host)
        self.assertIn("loopback/`.localhost` allowlist", host)
        for condition in ("exact registered Portless origin", "loopback hostname resolution",
                          "trusted HTTPS", "final main-frame origin", "before saving",
                          "unexpected redirect, origin change, or viewport mismatch"):
            self.assertIn(condition, web)


if __name__ == '__main__':
    unittest.main()
