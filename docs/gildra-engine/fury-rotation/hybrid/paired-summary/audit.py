"""One offline check of the committed evidence, without rerunning the solver."""

from pathlib import Path
import subprocess as sp
import sys
import tempfile

HERE = Path(__file__).resolve().parent
BUDGET = HERE.parent / "budget-check"


def same(expected, data):
    if expected.read_bytes() != data:
        raise ValueError(f"mismatch: {expected}")
    print("verified", expected.relative_to(HERE.parent))


def run(report, script, *args):
    same(report, sp.check_output([sys.executable, "-B", script, *args]))


def main():
    for src in [HERE, BUDGET]:
        sp.run(["sha256sum", "--quiet", "-c", src / "inputs.sha256"], check=True)
    run(HERE / "tests.txt", HERE / "tests.py")
    run(HERE / "close.txt", HERE / "close.py", "--check", HERE / "close.jsonl")
    with tempfile.TemporaryDirectory() as work:
        result = Path(work) / "rows.csv"
        run(BUDGET / "check.txt", BUDGET / "verify.py", BUDGET / "runs", result)
        same(BUDGET / "results.csv", result.read_bytes())
        sp.run([sys.executable, "-B", BUDGET / "test_verify.py"], check=True)
        for group, previous in [("deadline", []), ("sync", [HERE / "deadline/runs"])]:
            root = HERE / group
            run(
                root / "clock.txt",
                HERE / "clocks.py",
                "--check",
                root / "runs",
                root / "clock.jsonl",
            )
            run(
                root / "check.txt",
                HERE / "compare.py",
                root / "runs",
                result,
                *previous,
            )
            same(root / "changes.csv", result.read_bytes())


if __name__ == "__main__":
    main()
