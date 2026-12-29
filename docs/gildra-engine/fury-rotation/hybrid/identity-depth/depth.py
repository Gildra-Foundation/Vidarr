"""Three independent short confirmations and an isolated cold single-profile cost."""

from hashlib import sha256
import csv
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
REPLAY = HERE.parent / "identity-replay"
sys.path.insert(0, str(REPLAY))
import collect as inputs
import compare as c
from stats import timing

r = inputs.r
SEEDS = (12039141, 12039142, 12039143)
N = 512
DEEP = 4096


def schedule():
    for i, seed in enumerate(SEEDS):
        yield f"all-{i}", inputs.PROFILES, N, seed, 3
        pair = [("short", N, seed), ("reference", DEEP, r.SEEDS["plate"])]
        for label, n, s in (pair if i % 2 == 0 else pair[::-1]):
            yield f"{label}-{i}", inputs.PROFILES[:1], n, s, 1


def collect(exe, out):
    out.mkdir()
    for name, p, n, s, width in schedule():
        r.GROUPS = n
        r.record(
            exe,
            out / name,
            profiles=p,
            series=lambda: [("plate", [11], width)],
            seeds={"plate": s},
            memory_mib=192,
        )


def audit(folder):
    full, control = c.read_runs(REPLAY / "precision")
    c.require(len(c.table(REPLAY / "precision/time.csv")) == 6, "replay")
    _, lots, classes = c.market()
    times = {"all": [], "short": [], "reference": []}
    matrix = []
    for name, profiles, n, seed, width in schedule():
        path = folder / name
        (cost,) = c.table(path / "time.csv")
        meta = json.loads((path / "resources.jsonl").read_text())
        raw = (path / "plate-11.json").read_bytes()
        rows = json.loads(raw)
        c.require(
            sha256(raw).hexdigest() == cost["digest"]
            and cost["mode"] == "plate"
            and int(cost["jobs"]) == 11
            and int(cost["resident"]) == width,
            name,
        )
        c.require(
            len(rows) == meta["resources"]["profiles"] == len(profiles)
            and meta["complete"]["jobs"] == [x["summary"] for x in rows],
            name,
        )
        times[name.split("-")[0]].append(cost)
        if name.startswith("all"):
            for case, row, ref in zip(inputs.CASES, rows, control, strict=True):
                c.verify(
                    row,
                    ref,
                    n,
                    lots,
                    classes,
                    case["profile"],
                    plate_seed=seed,
                    control_groups=DEEP,
                )
                best = next(
                    v for v in row[row["summary"]["stage"]]["ranking"] if v["index"]
                )
                report = c.summarize(case, row, ref)
                matrix.append(
                    dict(
                        seed=seed,
                        **report,
                        purchase_match=int(best["index"] == report["control_purchase"]),
                    )
                )
        else:
            c.require(rows[0] == (full[0] if n == DEEP else current), name)
        if name.startswith("all"):
            current = rows[0]
    return times, matrix


def report(times, matrix):
    for seed in (*SEEDS, None):
        batch = [v for v in matrix if seed is None or v["seed"] == seed]
        matched = sum(v["matched_purchases"] for v in batch)
        print("seed", seed or "all", "profiles", len(batch), "purchases", matched)
        for k in ("leader_match", "purchase_match", "unresolved", "top5_purchase"):
            print(k, sum(v[k] for v in batch))
        print("refined", sum(v["stage"] == "refined" for v in batch))
        print(
            "mean and max absolute gain deviation pp",
            sum(v["sum_abs_pp"] for v in batch) / matched,
            max(v["max_abs_pp"] for v in batch),
        )
        print("maximum control regret pp", max(v["regret_pp"] for v in batch))
    print("schedule count median_s min_s max_s CPU_median_s peak_MiB")
    for mode, cost in times.items():
        print(mode, len(cost), *(f"{v:.4f}" for v in timing(cost)))
    print(
        "single depth change wall CPU",
        *(
            a / b
            for a, b in zip(
                timing(times["reference"])[::3], timing(times["short"])[::3]
            )
        ),
    )


if __name__ == "__main__":
    if sys.argv[1] == "run":
        collect(Path(sys.argv[2]).resolve(), Path(sys.argv[3]))
    else:
        costs, results = audit(HERE / "runs")
        if sys.argv[1] == "csv":
            out = csv.DictWriter(
                sys.stdout, fieldnames=results[0].keys(), lineterminator="\n"
            )
            out.writeheader()
            out.writerows(results)
        elif sys.argv[1] == "summary":
            report(costs, results)
        else:
            raise ValueError(sys.argv[1])
