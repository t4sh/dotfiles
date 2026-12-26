"""Public preference and refresh fixtures using disposable checkout/profile data."""
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]

class PublicPreferences(unittest.TestCase):
    @unittest.skipUnless(sys.platform == 'darwin', 'macOS preference tools required')
    def test_terminal_velja_bookmarks_fail_audit_and_are_sanitized(self):
        for fmt in (plistlib.FMT_BINARY, plistlib.FMT_XML):
            with self.subTest(format=fmt), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                (root / '.node-version').write_text((ROOT / '.node-version').read_text())
                terminal = root / 'apps/terminal/terminal.plist'
                velja = root / 'apps/velja/velja.plist'
                terminal.parent.mkdir(parents=True)
                velja.parent.mkdir(parents=True)
                terminal.write_bytes(plistlib.dumps({'Window Settings': {
                    'One': {'FontSize': 14, 'BackgroundImageBookmark': b'book-fixture-private'},
                    'Two': {'FontSize': 16, 'BackgroundImageBookmark': b'book-fixture-private'},
                }}, fmt=fmt))
                velja.write_bytes(plistlib.dumps({'defaultBrowser': 'com.apple.Safari',
                    'userApplicationsDirectoryBookmark': b'book-fixture-private',
                    'browserProfileDirectorySandboxURLBookmark': b'book-fixture-private'}, fmt=fmt))
                extra = root / 'apps/fixture/fixture.plist'
                extra.parent.mkdir(parents=True)
                extra.write_bytes(plistlib.dumps({'NSOSPLastRootDirectory': b'book-fixture-private', 'keep': True}, fmt=fmt))
                env = dict(os.environ, DOTFILES=str(root))
                audit = ['bash', str(ROOT / 'scripts/audit-app-prefs.sh')]
                result = subprocess.run(audit, env=env, capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('filesystem bookmark', result.stdout + result.stderr)
                self.assertNotIn('fixture-private', result.stdout + result.stderr)
                sanitize = ['bash', str(ROOT / 'scripts/sanitize-app-prefs.sh')]
                subprocess.run(sanitize, env=env, check=True, capture_output=True)
                self.assertEqual(plistlib.loads(extra.read_bytes()), {'keep': True})
                self.assertEqual(plistlib.loads(terminal.read_bytes()), {'Window Settings': {
                    'One': {'FontSize': 14}, 'Two': {'FontSize': 16}}})
                self.assertEqual(plistlib.loads(velja.read_bytes()), {'defaultBrowser': 'com.apple.Safari'})
                before = [terminal.read_bytes(), velja.read_bytes()]
                subprocess.run(sanitize, env=env, check=True, capture_output=True)
                self.assertEqual(before, [terminal.read_bytes(), velja.read_bytes()])
                subprocess.run(audit, env=env, check=True, capture_output=True)

    @unittest.skipUnless(sys.platform == 'darwin', 'macOS preference tools required')
    def test_betterzip_snapshot_omits_registration_and_archive_password(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'apps/betterzip').mkdir(parents=True)
            (root / '.node-version').write_text((ROOT / '.node-version').read_text())
            saved = root / 'apps/betterzip/betterzip.plist'
            saved.write_bytes(plistlib.dumps({'MIBRegCode': 'fixture-registration-code',
                                              'MIBSavePresets': [{'name': 'Fixture', 'password': 'fixture-password'}],
                                              'MIBShowAdditionalFinderActions': True}))
            env = dict(os.environ, DOTFILES=str(root))
            audit = subprocess.run(['bash', str(ROOT / 'scripts/audit-app-prefs.sh')],
                                   env=env, capture_output=True, text=True)
            self.assertNotEqual(audit.returncode, 0)
            self.assertIn('BetterZip registration or archive password', audit.stdout)
            subprocess.run(['bash', str(ROOT / 'scripts/sanitize-app-prefs.sh')],
                           env=env, check=True, capture_output=True)
            prefs = plistlib.loads(saved.read_bytes())
            self.assertNotIn('MIBRegCode', prefs)
            self.assertNotIn('password', prefs['MIBSavePresets'][0])
            self.assertTrue(prefs['MIBShowAdditionalFinderActions'])
            sanitized_bytes = saved.read_bytes()
            subprocess.run(['bash', str(ROOT / 'scripts/sanitize-app-prefs.sh')],
                           env=env, check=True, capture_output=True)
            self.assertEqual(saved.read_bytes(), sanitized_bytes)
            subprocess.run(['bash', str(ROOT / 'scripts/audit-app-prefs.sh')],
                           env=env, check=True, capture_output=True)

    @unittest.skipUnless(sys.platform == 'darwin', 'macOS preference tools required')
    def test_stabilization_cannot_restore_removed_registration(self):
        with tempfile.TemporaryDirectory() as directory:
            roots = [Path(directory) / name for name in ('stage', 'previous')]
            for root in roots:
                (root / 'apps/betterzip').mkdir(parents=True)
                (root / '.node-version').write_text((ROOT / '.node-version').read_text())
                path = root / 'apps/betterzip/betterzip.plist'
                path.write_bytes(plistlib.dumps({'MIBRegCode': 'fixture-registration',
                                                 'MIBShowAdditionalFinderActions': True}))
                subprocess.run(['bash', str(ROOT / 'scripts/sanitize-app-prefs.sh')],
                               env=dict(os.environ, DOTFILES=str(root)), check=True, capture_output=True)
            subprocess.run([sys.executable, str(ROOT / 'scripts/stabilize-plist-backups.py'),
                            *map(str, roots)], check=True, capture_output=True)
            self.assertEqual(plistlib.loads((roots[0] / 'apps/betterzip/betterzip.plist').read_bytes()),
                             {'MIBShowAdditionalFinderActions': True})

    def test_public_editor_defaults_preserve_trust_and_confirmations(self):
        for editor in ('zed', 'vscode', 'cursor'):
            result = subprocess.run([sys.executable, str(ROOT / 'scripts/public-editor-policy.py'),
                                     'check', '--editor', editor,
                                     str(ROOT / 'apps' / editor / 'settings.json')],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(sys.platform == 'darwin', 'macOS preference tools required')
    def test_editor_bypasses_are_rejected_and_sanitized_without_home_paths(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / '.node-version').write_text((ROOT / '.node-version').read_text())
            values = {
                'zed': {'session': {'trust_all_worktrees': True}},
                'vscode': {'security.workspace.trust.enabled': False,
                           'security.workspace.trust.untrustedFiles': 'open',
                           'git.allowNoVerifyCommit': True,
                           'security.promptForLocalFileProtocolHandling': False},
                'cursor': {},  # Default-disabled trust requires an explicit override.
            }
            for editor, settings in values.items():
                settings['editor.fontSize'] = 17
                path = root / 'apps' / editor / 'settings.json'
                path.parent.mkdir(parents=True)
                path.write_text('// keep this comment harmless: "trust_all_worktrees": true\n' +
                                json.dumps(settings, indent=2).replace('\n}', ',\n}') + '\n')
            audit = ['bash', str(ROOT / 'scripts/audit-app-prefs.sh')]
            sanitize = ['bash', str(ROOT / 'scripts/sanitize-app-prefs.sh')]
            env = dict(os.environ, DOTFILES=str(root))
            before = subprocess.run(audit, env=env, capture_output=True, text=True)
            self.assertNotEqual(before.returncode, 0)
            self.assertIn('unsafe public editor trust or confirmation policy', before.stdout)
            subprocess.run(sanitize, env=env, check=True, capture_output=True)
            subprocess.run(audit, env=env, check=True, capture_output=True)
            saved = {}
            for editor in values:
                path = root / 'apps' / editor / 'settings.json'
                saved[editor] = path.read_bytes()
                data = json.loads(path.read_text())
                self.assertEqual(data['editor.fontSize'], 17)
                if editor == 'zed':
                    self.assertIs(data['session']['trust_all_worktrees'], False)
                else:
                    self.assertIs(data['security.workspace.trust.enabled'], True)
                if editor == 'vscode':
                    self.assertIs(data['git.allowNoVerifyCommit'], False)
                    self.assertIs(data['security.promptForLocalFileProtocolHandling'], True)
                    self.assertEqual(data['security.workspace.trust.untrustedFiles'], 'prompt')
            subprocess.run(sanitize, env=env, check=True, capture_output=True)
            for editor in values:
                self.assertEqual((root / 'apps' / editor / 'settings.json').read_bytes(), saved[editor])

    @unittest.skipUnless(sys.platform == 'darwin', 'macOS preference tools required')
    def test_zed_runtime_blocks_are_removed_by_structure_not_indentation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / '.node-version').write_text((ROOT / '.node-version').read_text())
            path = root / 'apps/zed/settings.json'
            path.parent.mkdir(parents=True)
            # A nested member at root indentation and a column-zero closing brace,
            # as an earlier Context7 insert wrote them; strings contain braces.
            path.write_text('{\n'
                            '  "cursor_animation": {\n'
                            '    "enabled": true\n'
                            '  },\n'
                            '  "context_servers": {\n'
                            '    "mcp-server-github": {\n'
                            '      "enabled": true\n'
                            '    },\n'
                            '  \n'
                            '  "mcp-server-context7": {\n'
                            '    "command": "fixture",\n'
                            '    "args": ["{", "}"]\n'
                            '  }\n'
                            '},\n'
                            '  "theme": "fixture"\n'
                            '}\n')
            sanitize = ['bash', str(ROOT / 'scripts/sanitize-app-prefs.sh')]
            env = dict(os.environ, DOTFILES=str(root))
            subprocess.run(sanitize, env=env, check=True, capture_output=True)
            text = path.read_text()
            data = json.loads(text)
            self.assertNotIn('context_servers', data)
            self.assertNotIn('mcp-server-context7', text)
            self.assertEqual(data['theme'], 'fixture')
            self.assertIs(data['cursor_animation']['enabled'], True)
            subprocess.run(sanitize, env=env, check=True, capture_output=True)
            self.assertEqual(path.read_text(), text)

    @unittest.skipUnless(sys.platform == 'darwin', 'macOS preference tools required')
    def test_zed_runtime_blocks_ignore_braces_inside_jsonc_comments(self):
        for comment in ('// Example {', '// Example }', '/* Example { */'):
            with self.subTest(comment=comment), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                (root / '.node-version').write_text((ROOT / '.node-version').read_text())
                path = root / 'apps/zed/settings.json'
                path.parent.mkdir(parents=True)
                path.write_text('// Portable Zed preferences.\n'
                                '{\n'
                                '  "agent": {\n'
                                f'    {comment}\n'
                                '    "favorite_models": ["{"]\n'
                                '  },\n'
                                '  "context_servers": {\n'
                                f'    {comment}\n'
                                '    "fixture": {"enabled": true}\n'
                                '  }, // trailing note }\n'
                                '  "theme": "fixture"\n'
                                '}\n')
                sanitize = ['bash', str(ROOT / 'scripts/sanitize-app-prefs.sh')]
                env = dict(os.environ, DOTFILES=str(root))
                subprocess.run(sanitize, env=env, check=True, capture_output=True)
                text = path.read_text()
                self.assertTrue(text.startswith('// Portable Zed preferences.\n'))
                self.assertNotIn('Example', text)
                data = json.loads('\n'.join(line.split('//')[0] for line in text.splitlines()[1:]))
                self.assertNotIn('agent', data)
                self.assertNotIn('context_servers', data)
                self.assertEqual(data['theme'], 'fixture')
                subprocess.run(sanitize, env=env, check=True, capture_output=True)
                self.assertEqual(path.read_text(), text)

    @unittest.skipUnless(sys.platform == 'darwin', 'macOS preference tools required')
    def test_zed_runtime_member_separator_trivia(self):
        cases = {
            "block comment before comma": (
                '{\n  "context_servers": {"x": {}} /* note */,\n'
                '  "theme": "t"\n}\n'
            ),
            "comma on next line": (
                '{\n  "context_servers": {"x": {}}\n  ,\n  "theme": "t"\n}\n'
            ),
            "trailing comma on next line": (
                '{\n  "theme": "t",\n  "context_servers": {"x": {}}\n  ,\n}\n'
            ),
            "line comment before comma": (
                '{\n  "agent": {"a": 1} // c\n  , "theme": "t"\n}\n'
            ),
            "multiline comment after final member": (
                '{\n  "theme": "t",\n  "context_servers": {} /* note\n'
                '     continued */\n}\n'
            ),
            "multiline comment after separator": (
                '{\n  "agent": {}, /* note\n'
                '     continued */\n  "theme": "t"\n}\n'
            ),
        }
        for name, text in cases.items():
            with self.subTest(case=name), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                (root / '.node-version').write_text((ROOT / '.node-version').read_text())
                path = root / 'apps/zed/settings.json'
                path.parent.mkdir(parents=True)
                path.write_text(text)
                command = ['bash', str(ROOT / 'scripts/sanitize-app-prefs.sh')]
                env = dict(os.environ, DOTFILES=str(root))
                result = subprocess.run(command, env=env, text=True, capture_output=True)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                output = path.read_text()
                tokens = r'"(?:\\.|[^"\\])*"|/\*[\s\S]*?\*/|//[^\n]*'
                body = re.sub(tokens, lambda m: m[0] if m[0].startswith('"') else '', output)
                body = re.sub(r',(?=\s*[}\]])', '', body)
                self.assertEqual(json.loads(body), {'theme': 't'})
                if name.startswith('multiline comment'):
                    self.assertIn('/* note\n     continued */', output)
                subprocess.run(command, env=env, check=True, capture_output=True)
                self.assertEqual(path.read_text(), output)

    @unittest.skipUnless(sys.platform == 'darwin', 'macOS preference tools required')
    def test_zed_sanitizer_fails_closed_on_invalid_jsonc(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / '.node-version').write_text((ROOT / '.node-version').read_text())
            path = root / 'apps/zed/settings.json'
            path.parent.mkdir(parents=True)
            broken = '{\n  "context_servers": {\n    "x": {}\n  },\n},\n  "theme": 1\n}\n'
            path.write_text(broken)
            result = subprocess.run(['bash', str(ROOT / 'scripts/sanitize-app-prefs.sh')],
                                    env=dict(os.environ, DOTFILES=str(root)),
                                    capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('invalid Zed JSONC', result.stdout + result.stderr)
            self.assertEqual(path.read_text(), broken)

    def test_editor_policy_preserves_safe_jsonc_and_rejects_duplicate_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'settings.json'
            safe = ('// "security.workspace.trust.enabled": false is only a comment\n'
                    '{"security.workspace.trust.enabled": true, '
                    '"security.workspace.trust.untrustedFiles": "newWindow", '
                    '"label": "https://example.invalid/a//b",}\n')
            path.write_text(safe)
            command = [sys.executable, str(ROOT / 'scripts/public-editor-policy.py'),
                       '--editor', 'cursor', str(path)]
            subprocess.run(command[:2] + ['sanitize'] + command[2:], check=True, capture_output=True)
            self.assertEqual(path.read_text(), safe)
            subprocess.run(command[:2] + ['check'] + command[2:], check=True, capture_output=True)
            path.write_text('{"security.workspace.trust.enabled": false, '
                            '"security.workspace.trust.enabled": true}')
            before = path.read_bytes()
            result = subprocess.run(command[:2] + ['sanitize'] + command[2:],
                                    capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('duplicate setting', result.stderr)
            self.assertEqual(path.read_bytes(), before)

    def test_refresh_refuses_missing_or_stale_policy_before_installer(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for folder in ('scripts', 'agents', 'config'):
                (root / folder).mkdir()
            for file in ('scripts/gen-skillsfile.py', 'scripts/skill_lock_names.py',
                         'scripts/skill_holds.py', 'agents/.skill-lock.json',
                         'config/skill-install-resources.json', 'Skillsfile'):
                shutil.copyfile(ROOT / file, root / file)
            shutil.copytree(ROOT / 'scripts/vendor', root / 'scripts/vendor')
            # Resolution uses installed folder names; a fixture copy avoids real updates.
            shutil.copytree(ROOT / 'agents/skills', root / 'agents/skills')
            policy = root / 'config/skills-refresh-holds.json'
            command = [sys.executable, str(root / 'scripts/gen-skillsfile.py'), '--check']
            self.assertNotEqual(subprocess.run(command, capture_output=True).returncode, 0)
            shutil.copyfile(ROOT / 'config/skills-refresh-holds.json', policy)
            valid = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(valid.returncode, 0, valid.stderr)
            policy.write_text(json.dumps({'not-a-real-skill': 'fixture'}))
            self.assertNotEqual(subprocess.run(command, capture_output=True).returncode, 0)
            marker = root / 'installer-called'
            fake = root / 'npx'; fake.write_text('#!/bin/sh\ntouch "' + str(marker) + '"\n'); fake.chmod(0o755)
            env = dict(os.environ, NPX=str(fake), PYTHON_BIN=sys.executable)
            self.assertNotEqual(subprocess.run(['bash', str(root / 'Skillsfile')], env=env, capture_output=True).returncode, 0)
            self.assertFalse(marker.exists())

    @unittest.skipUnless(sys.platform == 'darwin', 'macOS preference tools required')
    def test_dock_home_paths_are_portable_without_removing_public_filter(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'macos').mkdir()
            (root / '.node-version').write_text((ROOT / '.node-version').read_text())
            dock = root / 'macos/dock-backup.plist'
            dock.write_bytes(plistlib.dumps({'persistent-apps': [{'tile-data': {'file-data': {'_CFURLString': Path.home().as_uri() + '/Apps/Fixture%20App.app/'}}}], 'persistent-others': []}))
            env = dict(os.environ, DOTFILES=str(root))
            subprocess.run(['/bin/bash', str(ROOT / 'scripts/sanitize-app-prefs.sh')], env=env, check=True, capture_output=True)
            data = plistlib.loads(dock.read_bytes())
            self.assertEqual(data['persistent-apps'][0]['tile-data']['file-data']['_CFURLString'], 'file://__HOME__/Apps/Fixture App.app/')
            self.assertNotIn('persistent-others', data)


if __name__ == '__main__':
    unittest.main()
