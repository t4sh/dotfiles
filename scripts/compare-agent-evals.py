"""Compare manually graded client runs from CSV on stdin (see agents/CLIENTS.md)."""
import csv
import sys


def compare(stream):
    rows = csv.reader(stream, strict=True)
    if next(rows, None) != ["client", "case", "result", "tokens"]:
        raise ValueError("expected CSV header client,case,result,tokens")
    runs = {}
    cases = set()
    for row in rows:
        if len(row) != 4:
            raise ValueError(f"line {rows.line_num}: expected four fields")
        client, case, result, tokens = (field.strip() for field in row)
        if not all(label and label.isprintable() for label in (client, case)):
            raise ValueError(f"line {rows.line_num}: supply printable client and case labels")
        if result not in {"pass", "fail"} or (tokens and not tokens.isdecimal()):
            raise ValueError(f"line {rows.line_num}: expected pass/fail and optional nonnegative tokens")
        scores = runs.setdefault(client, {})
        if case in scores:
            raise ValueError(f"line {rows.line_num}: duplicate client and case")
        scores[case] = (result, int(tokens) if tokens else None)
        cases.add(case)
    if len(runs) < 2:
        raise ValueError("supply results for at least two clients")

    if any(scores.keys() != cases for scores in runs.values()):
        print("Case sets differ. Compare only shared cases.", file=sys.stderr)
    for client, scores in sorted(runs.items()):
        passed = sum(result == "pass" for result, _ in scores.values())
        usage = [tokens for _, tokens in scores.values()]
        cost = "n/a"
        if passed and None not in usage:
            # Round to tenths without converting token counts to floats.
            tenths = (sum(usage) * 10 + passed // 2) // passed
            cost = f"{tenths // 10}.{tenths % 10}"
        print(f"{client}  passed {passed}/{len(scores)}  tokens/pass {cost}")
        for case in sorted(cases):
            result = scores[case][0] if case in scores else "missing"
            print(f"  {result:7}  {case}")


if __name__ == "__main__":
    if sys.stdin.isatty() or len(sys.argv) > 1:
        sys.exit("Usage: make agent-compare < results.csv (client,case,result,tokens)")
    try:
        compare(sys.stdin)
    except (ValueError, csv.Error) as error:
        sys.exit(f"Cannot compare results: {error}")
