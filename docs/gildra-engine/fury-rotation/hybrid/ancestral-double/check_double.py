"""Audit the two-slot control against the independent static tie survey."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from measure_double import GROUPS, HERE, profile, replay, need
import queue_check as queue


def source(name):
    (row,) = [
        r for r in replay.table(HERE.parent / "ancestral-market-order" / name)
        if (r["snapshot"], r["realm"], r["kit"]) == (replay.SNAPSHOT, replay.REALM, "eu81b")
    ]
    return row


def verify(audit, plate, full, market):
    digest, lots, classes = market
    ref, tie = source("markets.csv"), source("pairs.csv")
    f = audit["frozen"]
    need(all(audit[key] == plate[key] for key in ("actor", "audit", "frozen")), "freeze")
    need(f.get("priority_model", "fixed") == "fixed", "priority")
    need([v["index"] for v in f["predictions"]] == list(map(int, ref["top5"].split())), "order")
    first = f["predictions"][0]
    need(first["priority"] == float(tie["actual"]) and first["index"] == int(tie["local"]), "score")
    need(first["lots"] == [int(tie["head"]), int(tie["chest"])], "first purchase")
    raw = replay.inventory("party-intake/rows.csv")
    prepared = replay.inventory("party-prepared/markets.csv")
    record = raw[replay.SNAPSHOT, replay.REALM, "BloodElf81"]
    need(audit["trace"]["decisions"] == record["sha256"], "all decisions")
    kit = json.loads((HERE.parent / "independent-gear/kits.json").read_bytes())["eu81b"]
    (proof,) = [
        r["proof"] for g in json.loads((HERE.parent / "independent-gear/scan.json").read_bytes())
        for r in g if r.get("key") == "eu81b"
    ]
    with TemporaryDirectory() as work, patch.object(replay, "INPUT", Path(work)):
        case = profile(Path(work))
        replay.check_input(case, plate, kit, proof, digest, len(lots), raw, prepared)
    counts = int(ref["feasible"]), int(ref["unique"])
    need((f["feasible"], f["unique"]) == counts, "counts")
    with patch.dict(queue.KIT_COUNTS, {"eu81b": (int(record["head"]), int(record["chest"]), *counts)}):
        carts = queue.enumeration(case, audit["trace"], kit, proof, lots, classes)
    ranking = full["control"]["ranking"]
    need([c for c, _ in carts] == [(r["price"], *r["lots"]) for r in sorted(
        ranking, key=lambda x: x["index"])], "carts")
    tied = [v for v in queue.describe(case, carts) if v["gap"] == 0]
    need(len(tied) == int(ref["ties"]) == 1 and tied[0]["index"] == first["index"], "tie count")
    for name in ("head", "chest", "crit", "haste", "mastery", "vers"):
        need(tied[0][name] == int(ref[name]) == int(tie[name]), name)
    replay.verify(plate, full, GROUPS, lots, classes, case["profile"], plate_seed=replay.SEEDS["plate"])
    summary = replay.summarize(case, plate, full)
    left = plate[summary["stage"]]["ranking"]
    return summary, list(queue.prior.pairs(case["profile"], "plate_control", left, ranking))


def read(folder):
    return [json.loads((folder / f"{mode}.json").read_bytes()) for mode in ("audit", "plate", "control")]


if __name__ == "__main__":
    summary, pairs = verify(*read(Path(sys.argv[1])), replay.market())
    queue.prior.write_csv(Path(sys.argv[2]) / "summary.csv", [summary])
    queue.prior.write_csv(Path(sys.argv[2]) / "intervals.csv", pairs)
