"""Diagnostic only. Compare full MID profiles on fixed packs, never select winners."""

import csv
import subprocess
import sys
import tempfile
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import gem_grid as grid

CASES = [(p, n, k) for p in grid.PROFILES for n in (2, 5, 9) for k in (2, 3, 10)]
DATA = Path("tests/area_gear.csv")


def measure(i, trials=3000):
    profile, n, key = CASES[i]
    batch = grid.PROFILES[profile]
    gem, *hands = grid.rows(profile)[key]
    slot = batch.ROWS.index(tuple(hands))
    kwargs = dict(full=True) if profile == "MID1" else {}
    result = batch.sample(slot, trials, 57000000 + i, gem=gem, targets=n, **kwargs)
    return dict(profile=profile, targets=n, key=key, **result)


def reference():
    with ThreadPoolExecutor(4) as pool:
        rows = list(pool.map(measure, range(len(CASES))))
    writer = csv.DictWriter(sys.stdout, fieldnames=rows[0], lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)


def predict(profile, n, keys, trials=5000):
    rows = list(grid.lines(profile))
    flag = "--trinket-effects" if profile == "MID1" else "--mid2"
    seed = 58000000 + 100 * list(grid.PROFILES).index(profile) + n
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "phase.txt"
        path.write_text("150000 0 1 " + " ".join(map(str, range(1, n + 1))) + "\n")
        out = subprocess.check_output(
            [
                "target/release/examples/rage_search",
                "3",
                str(trials),
                str(seed),
                "--native",
                "150",
                "--phases",
                str(path),
                "--area-probe",
                flag,
                str(grid.PROFILES[profile].PROFILE),
            ],
            input="".join(rows[k] for k in keys),
            text=True,
        )
    scores = []
    for dps, se, count in map(str.split, out.splitlines()):
        if int(count) != trials:
            raise ValueError("Incomplete Rust sample")
        scores.append((float(dps), float(se)))
    if len(scores) != len(keys):
        raise ValueError("Incomplete grid")
    return scores


def replay():
    with DATA.open() as f:
        rows = list(csv.DictReader(f))
    for i, ((profile, n, k), r) in enumerate(zip(CASES, rows, strict=True)):
        if (profile, n, k, 57000000 + i, 3000) != (
            r["profile"],
            int(r["targets"]),
            int(r["key"]),
            int(r["seed"]),
            int(r["n"]),
        ):
            raise ValueError(r)
    for start in range(0, len(rows), 3):
        profile, n, _ = CASES[start]
        group = rows[start : start + 3]
        predictions = predict(profile, n, [int(r["key"]) for r in group])
        base = float(group[0]["dps"])
        model = predictions[0][0]
        for r, (dps, se) in zip(group, predictions, strict=True):
            sim = float(r["dps"])
            print(
                profile,
                n,
                r["key"],
                f"{sim:.2f} {dps:.2f} {100*(dps/sim-1):+.4f}% {100*(dps/model-sim/base):+.4f}pp",
                flush=True,
            )


if __name__ == "__main__":
    if len(sys.argv) == 2:
        reference()
    elif len(sys.argv) == 1:
        replay()
    else:
        raise SystemExit(
            "Pass one SimC binary to regenerate, or no arguments to replay"
        )
