"""Final release markers select native checks and keep documented defaults."""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]


def evaluate(expression, event, message='', full=False, apple_silicon=False):
    expression = expression.strip()
    if expression.startswith('${{'):
        expression = expression[3:-2].strip()
    expression = expression.replace('github.event.head_commit.message', 'message')
    expression = expression.replace('github.event_name', 'event')
    expression = expression.replace('inputs.full', 'full')
    expression = expression.replace('inputs.apple_silicon', str(apple_silicon))
    expression = expression.replace('&&', ' and ').replace('||', ' or ')
    expression = re.sub(r'!(?!=)', ' not ', expression)
    return eval(expression.strip(), {'__builtins__': {}},
                dict(event=event, message=message, full=full, contains=lambda a, b: b in a))


def push_ignored_paths(text):
    push = re.search(r'^  push:\n(.*?)(?=^  \S|\Z)', text, re.M | re.S)
    return re.findall(r"^      - '([^']+)'$", push.group(1), re.M)


def matching_push(paths, ignored):
    def matches(path, pattern):
        # GitHub path filters distinguish * (one segment) from ** (any path).
        regex = re.escape(pattern).replace(r'\*\*', '.*').replace(r'\*', '[^/]*')
        return re.fullmatch(regex, path) is not None

    return any(not any(matches(path, pattern) for pattern in ignored)
               for path in paths)


class ReleaseWorkflowTests(unittest.TestCase):
    def test_windows_release_runs_for_dispatch_or_marked_main_push(self):
        text = (ROOT / '.github/workflows/windows-verify.yml').read_text()
        self.assertRegex(text, r'push:\s+branches: \[main\]')
        expression = re.search(r'^    if: (.+)$', text, re.M).group(1)
        self.assertTrue(evaluate(expression, 'push', 'release [full ci]'))
        self.assertTrue(evaluate(expression, 'workflow_dispatch'))
        self.assertFalse(evaluate(expression, 'push', 'ordinary maintenance'))
        self.assertNotIn('[skip ci]', text)

    def test_windows_release_runs_native_skill_integrity_fixture(self):
        text = (ROOT / '.github/workflows/windows-verify.yml').read_text()
        command = 'pwsh -NoProfile -File tests/test_windows_skill_integrity.ps1'
        self.assertIn(command, text)
        self.assertLess(text.index('uv python install 3.12'), text.index(command))
        self.assertLess(text.index(command), text.index('Run native Windows fixtures'))

    def test_intel_uses_verified_ripgrep_before_fixtures(self):
        text = (ROOT / '.github/workflows/macos-verify.yml').read_text()
        steps = text.split('      - name: ')
        brew = next(step for step in steps if 'brew install ripgrep' in step)
        self.assertIn("if: runner.arch == 'ARM64'", brew)
        intel = next(step for step in steps if "if: runner.arch == 'X64'" in step)
        self.assertRegex(intel, r'sha256=[0-9a-f]{64}\n')
        commands = ['curl --fail', 'shasum -a 256 -c -', 'tar -xzf', '"$release/rg" --version', '>> "$GITHUB_PATH"']
        positions = [intel.index(command) for command in commands]
        self.assertEqual(positions, sorted(positions))
        self.assertLess(text.index(intel), text.index('make test-public'))

    def test_public_mac_runner_selection(self):
        text = (ROOT / '.github/workflows/macos-verify.yml').read_text()
        self.assertRegex(text, r'(?m)^  pull_request:$')
        self.assertRegex(text, r'(?m)^  push:$')
        self.assertRegex(text, r'(?s)workflow_dispatch:.*apple_silicon:.*type: boolean.*default: false')
        runner = re.search(r'^    runs-on: (.+)$', text, re.M).group(1)
        for event in ('push', 'pull_request', 'workflow_dispatch'):
            for apple_silicon in (False, True):
                with self.subTest(event=event, apple_silicon=apple_silicon):
                    arm = event == 'workflow_dispatch' and apple_silicon
                    self.assertEqual(evaluate(runner, event, apple_silicon=apple_silicon),
                                     'macos-26' if arm else 'macos-26-intel')

    def test_mac_release_uses_full_fixtures_and_preserves_smoke_default(self):
        text = (ROOT / '.github/workflows/macos-verify.yml').read_text()
        fixture_command = 'make test-ci-smoke' if '[full ci]' in text else 'make test-public'
        self.assertLess(text.index('brew install ripgrep'), text.index(fixture_command),
                        'Preference-audit fixtures require Ripgrep')
        if '[full ci]' not in text:
            # Public Mac validation already runs its complete fixture target on every push.
            self.assertIn('make test-public', text)
            return
        timeout = re.search(r'^    timeout-minutes: (.+)$', text, re.M).group(1)
        cases = [('push', 'ordinary maintenance', False, 5),
                 ('push', 'release [full ci]', False, 20),
                 ('workflow_dispatch', '', True, 20),
                 ('workflow_dispatch', '', False, 5),
                 ('pull_request', 'release [full ci]', False, 5)]
        conditions = re.findall(r'^        if: (.+)$', text, re.M)
        self.assertEqual(len(conditions), 3)
        for event, message, full, expected_timeout in cases:
            with self.subTest(event=event, message=message, full=full):
                self.assertEqual(evaluate(timeout, event, message, full), expected_timeout)
                expected_full = expected_timeout == 20
                self.assertEqual(bool(evaluate(conditions[0], event, message, full)), not expected_full)
                for condition in conditions[1:]:
                    self.assertEqual(bool(evaluate(condition, event, message, full)), expected_full)

    def test_private_platform_pushes_skip_reviews_preserve_release_receipts(self):
        mac = (ROOT / '.github/workflows/macos-verify.yml').read_text()
        windows = (ROOT / '.github/workflows/windows-verify.yml').read_text()
        gitleaks = (ROOT / '.github/workflows/gitleaks.yml').read_text()
        if '[full ci]' not in mac:
            # Public workflows retain their own automatic verification policy.
            self.assertIn('make test-public', mac)
            self.assertNotIn('public-projection/', mac + windows + gitleaks)
            return

        mac_ignored = push_ignored_paths(mac)
        windows_ignored = push_ignored_paths(windows)
        self.assertEqual(mac_ignored, windows_ignored,
                         'Private native release pushes must use the same path scope')
        review_paths = [
            'public-projection/README.md',
            'public-projection/january-2027-candidate-verification.md',
            'public-projection/pending/skill-hold-guard.md',
            'public-projection/public-scope-review-2026-10-10.md',
            'public-projection/public-commit-body-2026-10-10.txt',
        ]
        receipt_path = 'public-projection/receipts/release-20270108.md'
        for ignored in (mac_ignored, windows_ignored):
            for path in review_paths:
                with self.subTest(path=path):
                    self.assertFalse(matching_push([path], ignored))
            self.assertFalse(matching_push(review_paths, ignored))
            self.assertFalse(matching_push(
                ['agents/skills/example/SKILL.md', 'agents/.skill-lock.json', 'Skillsfile'],
                ignored))
            self.assertTrue(matching_push([receipt_path], ignored))
            self.assertTrue(matching_push([*review_paths, receipt_path], ignored))
            for path in ('scripts/link.sh', 'install.ps1', 'config/public-projection.tsv',
                         'config/skills-refresh-holds.json',
                         'agents/rules/23-verification.md',
                         '.github/workflows/macos-verify.yml'):
                with self.subTest(path=path):
                    self.assertTrue(matching_push([*review_paths, path], ignored))
        self.assertTrue(matching_push(review_paths, push_ignored_paths(gitleaks)))
        self.assertTrue(matching_push([receipt_path], push_ignored_paths(gitleaks)))


if __name__ == '__main__':
    unittest.main()
