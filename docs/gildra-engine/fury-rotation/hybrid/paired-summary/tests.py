"""Count whole suites, extra census and mutation outcomes across the reports."""

import csv
from pathlib import Path
import runpy
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
tools = runpy.run_path(str(ROOT / "level-summary/check.py"))
counts, campaign, require, report, cwd = [
    tools[n] for n in ("counts", "campaign", "require", "report", "MARKET")
]
RUST = {
    "charge-deadline": (6, 3),
    "plate-partition": (17, 5),
    "owned-price": (8, 2),
    "paired-dps": (18, 5),
    "direct-market": (8, 3),
    "market-blocks": (8, 2),
    "wild-sync": (7, 4),
}


def validate(rows, updated=False):
    for crate, n, passed, extra in [
        ("retail-formulas", 37 if updated else 38, 731 if updated else 727, 0),
        ("retail-market", 8, 66, 1),
        ("census", 1, 1, 0),
    ]:
        group = [x for x in rows if x[0] == crate]
        require(len(group) == len(set(x[1] for x in group)) == n, crate)
        require(
            [sum(int(x[k]) for x in group) for k in range(2, 7)]
            == [passed, 0, extra, 0, 51 if crate == "census" else 0],
            crate,
        )
    require(len(rows) == (46 if updated else 47), "suite count")


def main():
    if sys.argv[1:]:
        latest = sys.argv[1] == "--latest"
        args = sys.argv[2:] if latest else sys.argv[1:]
        rows = [
            r
            for name, path in zip(
                ("retail-formulas", "retail-market", "census"),
                args,
                strict=True,
            )
            for r in counts(name, Path(path))
        ]
        validate(rows, latest)
        writer = csv.writer(sys.stdout, lineterminator="\n")
        writer.writerow(tools["FIELDS"])
        writer.writerows(rows)
        return
    require(len(sys.argv) == 1, "usage")
    with (HERE / "tests.csv").open() as f:
        reader = csv.reader(f)
        require(next(reader) == tools["FIELDS"], "header")
        validate(list(reader))
    print("release d3c1da96", 727, 66, 1)
    with (HERE / "latest.csv").open() as f:
        reader = csv.reader(f)
        require(next(reader) == tools["FIELDS"], "header")
        validate(list(reader), True)
    print("release da636b69", 731, 66, 1)
    total = 0
    for folder, spec in RUST.items():
        with (ROOT / folder / "mutations.csv").open() as f:
            rows = list(csv.DictReader(f))
        if folder == "plate-partition":
            for row in rows:
                row["failed"] = row["failures"]
        total += campaign(rows, *spec)
        print(folder, "caught", spec[0])
    print("Rust mutants", total)
    with (ROOT / "direct-tolerance/mutations.csv").open() as f:
        rows = list(csv.DictReader(f))
    require(
        rows[0]["mutation"] == "baseline" and rows[-1]["mutation"] == "restored",
        "controls",
    )
    require(len(set(x["mutation"] for x in rows)) == len(rows) == 13, "mutations")
    for x in rows:
        edit = x["mutation"] not in ("baseline", "restored")
        require(
            x["tests"] == "3"
            and x["status"] == ("killed" if edit else "clean")
            and bool(x["failed"]) == edit,
            "analysis mutations",
        )
    print("Python mutants", len(rows) - 2)
    for folder in ("partition-heap", "market-blocks"):
        report(folder + "/check.txt", ROOT / folder / "check.py", cwd=cwd)
    report("paired-dps/check.txt", ROOT / "paired-dps/measure.py")
    report(
        "charge-deadline/summary.csv",
        ROOT / "charge-deadline/check.py",
        ROOT / "charge-deadline",
    )
    report(
        "wild-sync/summary.csv",
        ROOT / "wild-sync/summarize.py",
        ROOT / "wild-sync/after.csv",
    )
    direct = ROOT / "direct-market"
    report("direct-market/check.txt", direct / "verify.py", direct / "runs", cwd=cwd)
    report("direct-market/corruptions.txt", direct / "test_verify.py", cwd=cwd)
    report(
        "direct-market/close.txt",
        ROOT / "close-purchases/verify.py",
        direct / "close.json",
        cwd=cwd,
    )
    with tempfile.TemporaryDirectory() as work:
        import subprocess

        folder = ROOT / "direct-tolerance"
        subprocess.run([sys.executable, "-B", folder / "analyze.py", work], check=True)
        for f in ("bounds.csv", "policies.csv", "comparisons.csv"):
            require((folder / f).read_bytes() == (Path(work) / f).read_bytes(), f)
        print("verified direct-tolerance")


if __name__ == "__main__":
    main()
