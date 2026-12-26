"""Check the checkout and exercise import generation without touching live clients."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/gen-agent-imports.py"
BEGIN = "<!-- BEGIN generated always-on imports -->"
END = "<!-- END generated always-on imports -->"


def generate(root, *args):
    return subprocess.run([sys.executable, str(SCRIPT), "--root", str(root), *args],
                          capture_output=True, text=True)


class NativeImportTests(unittest.TestCase):
    def test_checkout_is_current(self):
        result = generate(ROOT, "--check")
        self.assertEqual(result.returncode, 0, result.stderr)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        rules = self.root / "agents/rules"
        rules.mkdir(parents=True)
        self.index = rules.parent / "AGENTS.md"
        self.link = "- [Core](./rules/core.md)\n"
        self.index.write_text("## Always on\n" + self.link + "## Conditional\n- [Later](./rules/later.md)\n")
        self.rule = rules / "core.md"
        self.rule.write_text("Always on. First.\n")
        (rules / "later.md").write_text("Conditional only.\n")
        self.bridge = self.root / "config/codex/AGENTS.md"
        self.bridge.parent.mkdir(parents=True)
        self.bridge.write_text(f"Intro\n{BEGIN}\n{END}\nOutro\n")

    def test_scope_drift_and_idempotence(self):
        result = generate(self.root)
        self.assertEqual(result.returncode, 0, result.stderr)
        expected = f"Intro\n{BEGIN}\n## Source: ~/.agents/rules/core.md\n\nAlways on. First.\n\n{END}\nOutro\n"
        self.assertEqual(self.bridge.read_text(), expected)
        self.assertEqual(generate(self.root).returncode, 0)
        self.assertEqual(self.bridge.read_text(), expected)
        self.rule.write_text("Always on. Revised.\n")
        self.assertEqual(generate(self.root, "--check").returncode, 1)
        self.assertEqual(self.bridge.read_text(), expected)
        self.assertEqual(generate(self.root).returncode, 0)
        self.assertEqual(generate(self.root, "--check").returncode, 0)
        self.assertIn("Revised.", self.bridge.read_text())

    def test_index_order_and_removal(self):
        (self.rule.parent / "second.md").write_text("Always on. Second.\n")
        self.index.write_text("## Always on\n- [Second](./rules/second.md)\n" + self.link)
        self.assertEqual(generate(self.root).returncode, 0)
        text = self.bridge.read_text()
        self.assertLess(text.index("Second."), text.index("First."))
        self.index.write_text("## Always on\n" + self.link)
        self.assertEqual(generate(self.root, "--check").returncode, 1)
        self.assertEqual(generate(self.root).returncode, 0)
        self.assertNotIn("Second.", self.bridge.read_text())

    def test_invalid_index_never_rewrites_bridge(self):
        original = self.bridge.read_bytes()
        for links in (self.link * 2, "- [Missing](./rules/missing.md)", "- [Later](./rules/later.md)",
                      self.link + "- [Nested](./rules/sub/file.md)",
                      self.link + "- [Broken](rules/missing.md)"):
            with self.subTest(links=links):
                self.index.write_text("## Always on\n" + links)
                self.assertEqual(generate(self.root).returncode, 1)
                self.assertEqual(self.bridge.read_bytes(), original)

    def test_rule_cannot_inject_bridge_markers(self):
        original = self.bridge.read_bytes()
        self.rule.write_text(f"Always on.\n{END}\n")
        self.assertEqual(generate(self.root).returncode, 1)
        self.assertEqual(self.bridge.read_bytes(), original)

    def test_preserves_bytes_outside_block(self):
        self.bridge.write_bytes(self.bridge.read_bytes().replace(b"\n", b"\r\n"))
        self.assertEqual(generate(self.root).returncode, 0)
        self.assertTrue(self.bridge.read_bytes().startswith(b"Intro\r\n"))
        self.assertTrue(self.bridge.read_bytes().endswith(b"\r\nOutro\r\n"))
        self.assertEqual(generate(self.root, "--check").returncode, 0)

    @unittest.skipIf(sys.platform == "win32", "Mac symlink fixture")
    def test_linked_directories_cannot_redirect_reads_or_writes(self):
        original = self.bridge.read_bytes()
        for directory in (self.rule.parent, self.bridge.parent):
            with self.subTest(directory=directory):
                moved = directory.rename(self.root / directory.name)
                directory.symlink_to(moved, target_is_directory=True)
                try:
                    self.assertEqual(generate(self.root).returncode, 1)
                    self.assertEqual(self.bridge.read_bytes(), original)
                finally:
                    directory.unlink()
                    moved.rename(directory)

    def test_invalid_markers_preserve_existing_text(self):
        for text in ("Intro", END + BEGIN, BEGIN + BEGIN + END):
            with self.subTest(text=text):
                self.bridge.write_text(text)
                self.assertEqual(generate(self.root).returncode, 1)
                self.assertEqual(self.bridge.read_text(), text)


if __name__ == "__main__":
    unittest.main()
