"""Two preselected, unresolved MID2 budgets after the swing change."""

import json
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
BUDGET = HERE.parent / "budget-check"
sys.path.insert(0, str(BUDGET))
import run
import verify as v
from analyze import require, load, advance, evaluate

r = run.r
FILE = run.series.PROFILES[2]
SEED = {"plate": 37053207, "control": 40405597}
N = {"plate": 4096, "control": 65536}


def cases():
    root = BUDGET / "runs"
    plate = load(root / "plate", "plate-*.json")
    control = load(root / "control", "control-*.json")
    return [
        (i, s, control[i]) for i, s in enumerate(plate) if s["summary"]["unresolved"]
    ]


def collect(exe):
    pending = cases()
    require([i for i, *_ in pending] == [5, 14], "frozen set")
    jobs = [run.job(*run.CASES[k]) for k in (17, 38)]
    for mode in ("plate", "control"):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work) / "out"
            _, timing = r.measure(
                [
                    str(exe),
                    mode,
                    str(r.DATA),
                    str(r.FIX),
                    str(FILE),
                    "6",
                    "2",
                    str(SEED[mode]),
                    str(N[mode]),
                    str(folder),
                    "--exclude-omnium",
                    "--memory-mib",
                    "160",
                    *jobs,
                ]
            )
            meta = json.loads((folder / "complete.json").read_bytes())
            costs = json.loads((folder / "resources.json").read_bytes())
            rows = []
            for k, summary in enumerate(meta["jobs"]):
                record = {
                    p.stem: json.loads(p.read_bytes())
                    for p in (folder / str(k)).glob("*.json")
                }
                record["summary"] = summary
                rows.append(record)
            print(
                r.encode(dict(mode=mode, timing=timing, rows=rows, resources=costs)),
                flush=True,
            )


def check(src):
    plate, full = map(json.loads, src.read_text().splitlines())
    for data, mode in zip((plate, full), ("plate", "control")):
        t = data["timing"]
        require(
            data["mode"] == mode and data["resources"]["limit_bytes"] == 160 * 2**20,
            "grant",
        )
        print(
            mode,
            "wall",
            round(float(t["wall_s"]), 3),
            "CPU",
            round(float(t["user_s"]) + float(t["sys_s"]), 3),
            "RSS_MiB",
            round(t["max_rss_kib"] / 1024, 3),
        )
    for (i, prev, old), p, c in zip(cases(), plate["rows"], full["rows"], strict=True):
        for row, mode in zip((p, c), ("plate", "control")):
            require(
                row["audit"] == prev["audit"] and row["actor"] == prev["actor"], "input"
            )
            require(
                row["frozen"] == dict(prev["frozen"], seed=SEED[mode], groups=N[mode]),
                "prediction",
            )
        rank = c["control"]["ranking"]
        require(
            c["control"]["groups"] == N["control"]
            and c["control"]["seed"] == SEED["control"],
            "fresh",
        )

        def offers(xs):
            ids = {r["index"]: (r["lots"], r["price"]) for r in xs}
            require(len(ids) == len(xs), "unique carts")
            return ids

        v.market.JOBS[:] = [run.job(*run.CASES[k]) for k in (17, 38)]
        a = prev["audit"]
        trace = v.market.inventory("party-intake/rows.csv")
        key = (a["snapshot"], str(a["realm"]), v.market.WEARERS[2])
        trace[key] = dict(
            trace[key],
            variants=a["audit"]["distinct_inputs"],
            **{
                f: a["audit"]["reasons"].get(f, 0)
                for f in ("head", "chest", "required_level")
            }
        )
        for row, mode in ((c, "control"), (p, "plate")):
            v.market.verify_row(
                row,
                [5, 14].index(i),
                2,
                mode,
                trace,
                {key: prev["frozen"]},
                profiles=run.series.PROFILES,
                seeds=SEED,
                groups=N[mode],
            )

        require(offers(rank) == offers(old["control"]["ranking"]), "all variants")
        require(all(x["dps"] >= y["dps"] for x, y in zip(rank, rank[1:])), "order")
        carts = offers(prev["checked"]["ranking"])
        first = evaluate(p["checked"], SEED["plate"], N["plate"], carts)
        require(("refined" in p) == (first.upper_pp >= 0), "decision")
        final = (
            evaluate(
                p["refined"], advance(SEED["plate"], N["plate"]), 4 * N["plate"], carts
            )
            if "refined" in p
            else first
        )
        require(
            final.winner == p["summary"]["leader"]
            and (final.upper_pp >= 0) == p["summary"]["unresolved"],
            "final",
        )
        best = next(x for x in rank if x["index"])
        second = rank[1]
        print(
            i,
            "realm",
            p["audit"]["realm"],
            "old",
            prev["summary"]["leader"],
            old["control"]["ranking"][0]["index"],
            "new",
            final.winner,
            rank[0]["index"],
            "close",
            int(p["summary"]["unresolved"]),
            "purchase",
            best["index"],
            best["lots"],
            "price",
            best["price"],
            "gain_pp",
            round(best["gain_pct"], 6),
            "se_pp",
            round(best["se_pp"], 6),
            "second",
            second["index"],
            "outside",
            len(rank) - len(carts),
            "top5",
            best["index"] in carts,
        )


if __name__ == "__main__":
    if sys.argv[1] == "--check":
        check(Path(sys.argv[2]))
    else:
        collect(Path(sys.argv[1]).resolve())
