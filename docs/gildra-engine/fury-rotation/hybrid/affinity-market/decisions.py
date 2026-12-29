"""Confirm Nightborne and Haranir Horde finalists in a separate Rust process."""

import json
from statistics import median
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "ancestral-queue"))
from queue_run import market, invoke, save, trace, replay, need, SEEDS
from queue_check import enumeration
import audit_market

market.RACES = ("nightborne", "haranir_horde")
SEEDS.update(plate=70334123, control=70377457)
for label in ("plate", "control"):
    market.TRIALS[label] = (label, SEEDS[label], market.N)
audit_market.TRIALS = market.TRIALS
schedule = market.ORDER[:2]
repeats = (("plate", 1), ("control", 8), ("plate", 8), ("plate", 8), ("control", 8))


def repeat(root, binary):
    with TemporaryDirectory() as work:
        dest = Path(work) / "repeated"
        market.collect(binary, dest, schedule=repeats)
        for name in ["control.json", "plate.json"]:
            need(
                (dest / name).read_bytes() == (root / "runs" / name).read_bytes(), name
            )
        with (root / "runs/repeats.jsonl").open("xb") as f:
            f.write((dest / "runs.jsonl").read_bytes())


def freeze(binary, root):
    root.mkdir()
    with TemporaryDirectory() as work:
        tmp = Path(work)
        dest = tmp / "audit"
        cases = list(market.generate(tmp))
        r = invoke(binary, "audit", [tmp / c["profile"] for c in cases], dest)
        need(r.returncode == 0, r.stderr)
        expected = dict(
            complete_market=False, scope=replay.SCOPE, jobs=[dict(stage="frozen")] * 4
        )
        need(json.loads((dest / "complete.json").read_bytes()) == expected, "freeze")
        result = []
        for i, case in enumerate(cases):
            run = dest / str(i)
            f = json.loads((run / "frozen.json").read_bytes())
            need(
                f["groups"] == market.N
                and f["seed"] == SEEDS["plate"]
                and len(f["predictions"]) == 5
                and json.loads((run / "actor.json").read_bytes())["profile_sha256"]
                == case["sha256"],
                case,
            )
            result.append(dict(case=case, frozen=f, trace=trace(run)))
        save(root / "frozen.json", result)


def check(root):
    data, logs = audit_market.raw(root / "runs", schedule=schedule)
    raw = json.loads((root / "frozen.json").read_bytes())
    base = replay.BASE
    kits = json.loads((base / "independent-gear/kits.json").read_bytes())
    proofs = {
        x["key"]: x["proof"]
        for group in json.loads((base / "independent-gear/scan.json").read_bytes())
        for x in group
        if "key" in x
    }
    trace_rows = replay.inventory("party-intake/rows.csv")
    shape = replay.inventory("party-prepared/markets.csv")
    digest, lots, classes = replay.market()
    summary = []
    deltas = []
    with TemporaryDirectory() as work, patch.object(replay, "INPUT", Path(work)):
        for i, (case, before) in enumerate(
            zip(market.generate(Path(work)), raw, strict=True)
        ):
            key, kit = case["profile"], case["kit"]
            plate, control = data["plate"][i], data["control"][i]
            need(before["case"] == case and before["frozen"] == plate["frozen"], key)
            replay.check_input(
                case,
                plate,
                kits[kit],
                proofs[kit],
                digest,
                len(lots),
                trace_rows,
                shape,
            )
            reference = (
                replay.SNAPSHOT,
                replay.REALM,
                "BloodElf81" if case["level"] == "81" else "Dwarf90",
            )
            need(before["trace"]["decisions"] == trace_rows[reference]["sha256"], key)
            carts = enumeration(
                case, before["trace"], kits[kit], proofs[kit], lots, classes
            )
            audit_market.check_scores(key, plate, control, "plate", lots, classes)
            full = control["control"]["ranking"]
            need(len(carts) == len(full), key)
            for row in full:
                price, head, chest = carts[row["index"]][0]
                need(row["price"] == price and row["lots"] == [head, chest], row)
            summary.append(replay.summarize(case, plate, control))
            verified = plate[plate["summary"]["stage"]]["ranking"]
            index = {r["index"]: r for r in full}
            for r in verified:
                if r["index"] == 0:
                    continue
                other = index[r["index"]]
                deltas.append(
                    (
                        abs(r["gain_pct"] - other["gain_pct"]),
                        key,
                        r["index"],
                        r["lots"],
                        r["gain_pct"],
                        other["gain_pct"],
                    )
                )
    need(len(deltas) == 20, "paired purchases")
    print("worst", *max(deltas))
    for key in [
        "plate_leader",
        "control_leader",
        "top5_purchase",
        "unresolved",
        "unique",
        "outside_contenders",
        "outsiders",
        "regret_pp",
        "control_purchase",
        "final_groups",
        "mae_pp",
    ]:
        print(key, *(r[key] for r in summary))
    print(
        "purchase MAE pp",
        sum(r["sum_abs_pp"] for r in summary)
        / sum(r["matched_purchases"] for r in summary),
    )
    repeated, extra = audit_market.raw(
        root / "runs", filename="repeats.jsonl", schedule=repeats
    )
    need(repeated == data, "forecast changed on replay")
    for mode, n in [("plate", 8), ("control", 8), ("plate", 1)]:
        subset = [x for x in logs + extra if x["mode"] == mode and x["workers"] == n]
        wall = [float(x["wall_s"]) for x in subset]
        cpu = [float(x["user_s"]) + float(x["sys_s"]) for x in subset]
        print(
            mode,
            n,
            "workers",
            len(subset),
            "runs",
            "seconds min/median/max",
            min(wall),
            median(wall),
            max(wall),
            "CPU median",
            median(cpu),
            "peak KiB",
            max(x["max_rss_kib"] for x in subset),
        )
    for x in logs:
        print(
            x["mode"],
            "seconds",
            x["wall_s"],
            "CPU",
            float(x["user_s"]) + float(x["sys_s"]),
            "RSS KiB",
            x["max_rss_kib"],
        )


if __name__ == "__main__":
    cmd = sys.argv[1]
    root = Path(sys.argv[2])
    if cmd == "check":
        check(root)
    elif cmd == "repeat":
        repeat(root, Path(sys.argv[3]).resolve())
    elif cmd == "freeze":
        freeze(Path(sys.argv[3]).resolve(), root)
    elif cmd == "collect":
        with TemporaryDirectory() as work:
            cases = list(market.generate(Path(work)))
        rows = json.loads((root / "frozen.json").read_bytes())
        need(
            len(rows) == 4
            and [r["case"] for r in rows] == cases
            and all(
                len(r["frozen"]["predictions"]) == 5
                and r["frozen"]["seed"] == SEEDS["plate"]
                for r in rows
            ),
            "freeze first",
        )
        market.collect(Path(sys.argv[3]).resolve(), root / "runs", schedule)
    else:
        raise ValueError(cmd)
