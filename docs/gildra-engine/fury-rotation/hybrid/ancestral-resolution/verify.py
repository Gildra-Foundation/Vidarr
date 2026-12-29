"""Verify the frozen audit, previous data digests and complete 30-cart ranking."""

import csv
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
from statistics import mean
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from resolve import HERE, OLD, ORDER, market, need, replay, resolved
from queue_check import prior, enumeration, describe


def results(root):
    # Reuse the four-wearer verifier against old raw scores and new execution receipts.
    _, previous = prior.raw(OLD / "runs", (root / "previous.jsonl").resolve(), ORDER[:2])
    runs = root / "runs"
    logs = [json.loads(line) for line in (runs / "runs.jsonl").read_text().splitlines()]
    data = {}
    for (label, workers), log in zip(ORDER, logs, strict=True):
        body = (runs / f"{label}.json").read_bytes()
        (row,) = json.loads(body)
        info = log["resources"]
        need(
            (label, workers, market.TRIALS[label][0]) == (log["label"], log["workers"], log["mode"])
            and sha256(body).hexdigest() == log["digest"]
            and log["complete"]
            == dict(complete_market=False, scope=replay.SCOPE, jobs=[row["summary"]])
            and info["profiles"]
            == info["wearer_views"]
            == info["markets"]
            == info["captures"]
            == info["preparations"]
            == 1
            and info["limit_bytes"] == 192 << 20
            and info["workers"] == [workers]
            and 0 < log["max_rss_kib"] <= 192 * 1024
            and all(0 <= float(log[k]) < float("inf") for k in ("wall_s", "user_s", "sys_s"))
            and float(log["wall_s"]) > 0
            and float(log["user_s"]) > 0
            and all(
                len(log[k]) == 3 and all(isfinite(x) and x >= 0 for x in log[k])
                for k in ("load_before", "load_after")
            ),
            label,
        )
        data[label] = row
    # Compare one combined queue with the first three original rows and the
    # newly scored fourth row, including both full and shortlist rankings.
    with TemporaryDirectory() as work:
        for label, _ in ORDER[:2]:
            old = json.loads((OLD / "runs" / f"{label}.json").read_bytes())
            text = market.runner.encode(old[:3] + [data[label]]) + "\n"
            (Path(work) / f"{label}.json").write_text(text)
        _, combined = prior.raw(Path(work), (root / "original.jsonl").resolve(), ORDER[:2])
    return data, [*logs, *previous, *combined]


def check(root):
    rows = json.loads((root / "frozen.json").read_bytes())
    denied = json.loads((OLD / "rejected.json").read_bytes())
    need(rows[:-1] == json.loads((OLD / "frozen.json").read_bytes()), "previous frozen")
    current = rows[-1]
    data, logs = results(root)
    plate, control = data["plate"], data["control"]
    with TemporaryDirectory() as work, patch.object(replay, "INPUT", Path(work)):
        (case,) = resolved(Path(work))
        need(
            denied["case"] == case
            and current["profile_sha256"] == case["sha256"]
            and current["trace"] == denied["trace"]
            and current["frozen"] == plate["frozen"],
            "resolved input",
        )
        gear = replay.BASE / "independent-gear"
        kit = json.loads((gear / "kits.json").read_bytes())[case["kit"]]
        (proof,) = [
            r["proof"]
            for g in json.loads((gear / "scan.json").read_bytes())
            for r in g
            if r.get("key") == case["kit"]
        ]
        digest, lots, classes = replay.market()
        replay.check_input(
            case,
            plate,
            kit,
            proof,
            digest,
            len(lots),
            replay.inventory("party-intake/rows.csv"),
            replay.inventory("party-prepared/markets.csv"),
        )
        carts = enumeration(case, current["trace"], kit, proof, lots, classes)
    by_price = sorted(control["control"]["ranking"], key=lambda r: r["index"])
    need(
        [(r["price"], *r["lots"]) for r in by_price] == [c for c, _ in carts],
        "complete price order",
    )
    (ambiguous,) = [r for r in describe(case, carts) if r["pair"] == "ambiguous"]
    ratings = [ambiguous[k] for k in ("crit", "haste", "mastery", "vers")]
    values = sorted(set(ratings))
    rank = [values.index(v) for v in ratings]
    with (HERE.parent / "ancestral-ties/orders.csv").open() as f:
        (order,) = [r for r in csv.DictReader(f) if [int(r[k]) for k in "CHMV"] == rank]
    need(
        ratings == [445, 226, 275, 275]
        and order["first_two"] == "CM"
        and order["order"] == "CMVH"
        and by_price[ambiguous["index"]]["lots"] == [1860761620, 0],
        "tie case",
    )
    key = case["profile"]
    scores = {}
    for label in ("plate", "deep_a", "deep_b"):
        _, seed, n = market.TRIALS[label]
        row = data[label]
        need(row["frozen"] == dict(current["frozen"], seed=seed, groups=n), label + " frozen")
        scores[label] = prior.check_scores(key, row, control, label, lots, classes)
    summary = replay.summarize(case, plate, control)
    full = control["control"]["ranking"]
    tied = by_price[ambiguous["index"]]
    summary.update(
        weak_order=order["order"],
        tie_pair=order["first_two"],
        tie_id=tied["index"],
        tie_rank=full.index(tied) + 1,
        tie_gain=tied["gain_pct"],
        tie_contender=tied["contender"],
        deep_a=scores["deep_a"][0]["index"],
        deep_b=scores["deep_b"][0]["index"],
    )
    pairs = list(prior.pairs(key, "plate_control", scores["plate"], full))
    pairs.extend(prior.pairs(key, "deep_a_b", scores["deep_a"], scores["deep_b"]))
    return summary, pairs, logs


def report(root, out):
    summary, pairs, logs = check(root)
    prior.write_csv(out / "summary.csv", [summary])
    prior.write_csv(out / "intervals.csv", pairs)
    print("MATCH 4 previous shortlists and plate/control rankings")
    for key in (
        "unique",
        "leader_match",
        "top5_purchase",
        "outside_contenders",
        "unresolved",
        "tie_rank",
        "tie_pair",
    ):
        print(key, summary[key])
    for name in ("plate_control", "deep_a_b"):
        rows = [r for r in pairs if r["series"] == name and r["index"]]
        errors = [abs(r["delta_pp"]) for r in rows]
        print(
            name,
            len(rows),
            "MAE",
            round(mean(errors), 6),
            "max",
            round(max(errors), 6),
            "outside_95",
            sum(r["outside"] for r in rows),
        )
    # Combine only the four original eu81/eu90 requests. Preserve us90 as a separate test.
    with (OLD / "summary.csv").open() as f:
        previous = [row for row in csv.DictReader(f) if row["kit"] in ("eu81", "eu90")]
    need(
        len(previous) == 3 and len({r["profile"] for r in previous + [summary]}) == 4,
        "four original requests",
    )
    four = previous + [summary]
    for key in ("unique", "leader_match", "top5_purchase", "outside_contenders", "unresolved"):
        print("original four", key, sum(int(r[key]) for r in four))
    with (OLD / "intervals.csv").open() as f:
        together = [
            r for r in csv.DictReader(f) if r["profile"] in {s["profile"] for s in previous}
        ] + pairs
    for series in ("plate_control", "deep_a_b"):
        errors = [
            abs(float(r["delta_pp"])) for r in together if int(r["index"]) and r["series"] == series
        ]
        need(len(errors) == 20, series)
        print(
            "original four",
            series,
            len(errors),
            "MAE",
            round(mean(errors), 6),
            "max",
            round(max(errors), 6),
        )
    for i, log in enumerate(logs):
        print(
            "eu90" if i < len(ORDER) else ("previous" if i < len(ORDER) + 2 else "original"),
            log["label"],
            log["workers"],
            "wall",
            log["wall_s"],
            "CPU",
            round(float(log["user_s"]) + float(log["sys_s"]), 5),
            "RSS MiB",
            round(log["max_rss_kib"] / 1024, 3),
        )


if __name__ == "__main__":
    report(Path(sys.argv[1]), Path(sys.argv[2]))
