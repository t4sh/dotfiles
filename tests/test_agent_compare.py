"""Offline fixtures for the client comparison CLI."""
from pathlib import Path
import subprocess
import sys
import unittest


def compare(rows):
    script = Path(__file__).resolve().parents[1] / "scripts/compare-agent-evals.py"
    return subprocess.run([sys.executable, str(script)], input="client,case,result,tokens\n" + rows,
                          text=True, capture_output=True)


class ComparisonTests(unittest.TestCase):
    def test_failed_attempts_cost_tokens_and_missing_cases_are_unscored(self):
        result = compare("A,x,pass,100\nA,y,fail,50\nB,x,pass,\nC,y,fail,10\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("A  passed 1/2  tokens/pass 150.0", result.stdout)
        self.assertIn("B  passed 1/1  tokens/pass n/a", result.stdout)
        self.assertIn("C  passed 0/1  tokens/pass n/a", result.stdout)
        self.assertEqual(result.stdout.count("missing"), 2)
        self.assertIn("Case sets differ", result.stderr)

    def test_large_token_totals_keep_integer_precision(self):
        tokens = "9" * 350
        result = compare(f"A,x,pass,1\nB,x,pass,{tokens}\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"tokens/pass {tokens}.0", result.stdout)
        self.assertEqual(result.stderr, "")

    def test_invalid_or_duplicate_rows_never_produce_partial_scores(self):
        for row in ("A,x,fail,1", "B,y,pass,-1", "B,y,unknown,", "B,y,pass"):
            with self.subTest(row=row):
                result = compare("A,x,pass,1\nB,x,pass,2\n" + row)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("line 4", result.stderr)
                self.assertEqual(result.stdout, "")


if __name__ == "__main__":
    unittest.main()
