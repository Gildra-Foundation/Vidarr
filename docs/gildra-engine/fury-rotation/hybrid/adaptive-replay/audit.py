"""Verify the frozen sample independently of Cargo or external data."""

from contextlib import redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import subprocess as sp
import sys
import tempfile

import repeat
from compare_depth import CASE, HERE, KEY, check, require, budgets

PAIRED = HERE.parent / "paired-summary"


def same(name, content):
    require(content == (HERE / name).read_bytes(), name)
    print("verified", name)


def run(script, *args):
    return sp.check_output([sys.executable, "-B", script, *args])


def corruptions():
    trace = check.inventory("party-intake/rows.csv")
    caps = check.inventory("party-prepared/markets.csv")
    sizes = check.inventory("equipped-budget/bounds.csv")
    for key in caps:
        caps[key]["unique"] = sizes[key]["changed"]
    rows = json.loads((HERE / f"runs/equipped/plate-{KEY}.json").read_bytes())

    def validate(row, i):
        budgets([row])
        check.verify_row(
            row,
            i // 3,
            i % 3,
            "plate",
            trace,
            caps,
            profiles=CASE.PROFILES,
            seeds=CASE.SEEDS,
        )

    edits = [
        (0, lambda p: p["checked"]["contrasts"].update(next_groups=16384)),
        (0, lambda p: p["checked"]["contrasts"].pop("next_groups")),
        (0, lambda p: p["refined"].update(groups=16384)),
        (0, lambda p: p["refined"].update(seed=p["checked"]["seed"])),
        (0, lambda p: p["refined"]["contrasts"].update(next_groups=65536)),
        (0, lambda p: p["refined"]["ranking"].pop()),
        (3, lambda p: p["summary"].update(unresolved=False)),
        (3, lambda p: p["checked"]["contrasts"].update(next_groups=8192)),
        (4, lambda p: p["checked"]["contrasts"].update(next_groups=8192)),
        (4, lambda p: p["checked"]["contrasts"].pop("next_groups")),
        (3, lambda p: p["checked"]["contrasts"].pop("next_groups")),
    ]
    for i, edit in edits:
        row = deepcopy(rows[i])
        validate(row, i)
        edit(row)
        try:
            validate(row, i)
        except ValueError:
            continue
        raise AssertionError((i, edit))
    print("rejected altered reports", len(edits))


def invalid_trials(root):
    path = root / "bad.jsonl"
    trials = [
        json.loads(line) for line in (HERE / "repeat.jsonl").read_text().splitlines()
    ]
    edits = [
        lambda t: t["time"].update(wall_s="NaN"),
        lambda t: t["time"].update(sys_s="-1"),
        lambda t: t["time"].update(rss_kib=0),
        lambda t: t["time"].update(user_s="inf"),
        lambda t: t["time"].update(digest="0" * 64),
        lambda t: t["raw"]["resources"].update(profiles=0),
        lambda t: t.update(label="fixed"),
    ]
    for edit in edits:
        changed = deepcopy(trials)
        edit(changed[0])
        path.write_text("".join(json.dumps(t) + "\n" for t in changed))
        try:
            with redirect_stdout(StringIO()):
                repeat.check(path)
        except ValueError:
            continue
        raise AssertionError(edit)
    print("rejected altered trials", len(edits))


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        invalid_trials(root)
        a, b = root / "changes.csv", root / "independent.csv"
        same(
            "clock.txt",
            run(
                PAIRED / "clocks.py",
                "--check",
                HERE / "runs",
                HERE / "runs/clock.jsonl",
            ),
        )
        same(
            "check.txt",
            run(PAIRED / "compare.py", HERE / "runs", a, PAIRED / "sync/runs"),
        )
        same(a.name, a.read_bytes())
        same("lengths.txt", run(HERE / "compare_depth.py", HERE, b))
        same(b.name, b.read_bytes())
    corruptions()
    same("repeat.txt", run(HERE / "repeat.py", HERE / "repeat.jsonl"))
