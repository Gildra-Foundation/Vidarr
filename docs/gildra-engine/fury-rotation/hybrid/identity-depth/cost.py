"""Like-for-like short timing after the high-load tests, same frozen picks."""

from pathlib import Path
import json
from hashlib import sha256
import sys
from depth import SEEDS, HERE, inputs, c, r, timing, N


def replay(exe, folder):
    folder.mkdir()
    r.GROUPS = N
    for i, seed in enumerate(SEEDS):
        r.record(
            exe,
            folder / str(i),
            profiles=inputs.PROFILES,
            series=lambda: [("plate", [11], 3), ("control", [11], 3)],
            seeds=dict(plate=seed, control=r.SEEDS["control"]),
            memory_mib=192,
        )


def report(folder):
    _, lots, classes = c.market()
    stats = {"plate": [], "control": []}
    controls = set()
    for i, seed in enumerate(SEEDS):
        path = folder / str(i)
        a, b = c.read_runs(path)
        controls.add(sha256((path / "control-11.json").read_bytes()).hexdigest())
        costs = c.table(path / "time.csv")
        c.require(
            len(costs) == 2
            and a == json.loads((HERE / f"runs/all-{i}/plate-11.json").read_bytes()),
            "replay",
        )
        for t in costs:
            stats[t["mode"]].append(t)
        matches = 0
        for case, row, ref in zip(inputs.CASES, a, b, strict=True):
            c.verify(row, ref, N, lots, classes, case["profile"], plate_seed=seed)
            matches += int(
                row["summary"]["leader"] == ref["control"]["ranking"][0]["index"]
            )
        print(seed, "leader matches at short depth", matches)
    c.require(len(controls) == 1, "repeat")
    print("path median_s min_s max_s median_CPU_s peak_MiB")
    for mode, cost in stats.items():
        print(mode, *(f"{v:.4f}" for v in timing(cost)))
    print(
        "median ratio wall CPU",
        *(
            a / b
            for a, b in zip(timing(stats["control"])[::3], timing(stats["plate"])[::3])
        ),
    )


if __name__ == "__main__":
    if len(sys.argv) > 1:
        replay(Path(sys.argv[1]).resolve(), Path(sys.argv[2]))
    else:
        report(HERE / "cost")
