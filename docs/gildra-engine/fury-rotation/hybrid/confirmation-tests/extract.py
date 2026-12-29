"""Normalize Rust release test logs without local paths or completion order."""

import csv
from pathlib import Path
import re
import sys


def parse(path):
    name = None
    tests = []
    result = []
    for line in path.read_text().splitlines():
        if line.startswith("     Running "):
            name = line.split(" (")[0].split()[-1]
        if line.startswith("   Doc-tests"):
            name = line.split()[-1] + "-docs"
        if match := re.fullmatch(
            r"test ([^ ]+) \.\.\. (ok|ignored)(?:, .+)?",
            line.replace(" - should panic", ""),
        ):
            tests.append(match.groups())
        if line.startswith("test result:"):
            m = re.match(
                r"test result: ok\. (\d+) passed; 0 failed; (\d+) ignored;", line
            )
            if (
                not m
                or not name
                or len(tests) != int(m[1]) + int(m[2])
                or len(set(tests)) != len(tests)
            ):
                raise ValueError((line, name, len(tests)))
            if sum(t == "ok" for _, t in tests) != int(m[1]):
                raise ValueError((line, name))
            result.extend((name, k, t) for k, t in tests)
            name = None
            tests = []
    if not result or tests or name:
        raise ValueError(path)
    return sorted(result)


def main(root):
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["suite", "target", "test", "status"])
    for suite, count in (("formulas", 775), ("testall", 85), ("ignored", 1)):
        rows = parse(root / (suite + ".log"))
        if sum(t == "ok" for _, _, t in rows) != count:
            raise ValueError(suite)
        for row in rows:
            writer.writerow([suite, *row])


if __name__ == "__main__":
    main(Path(sys.argv[1]))
