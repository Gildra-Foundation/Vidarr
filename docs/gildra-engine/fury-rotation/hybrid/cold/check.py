"""Verify the cold-path reports, without running a model or reading combat logs."""

import csv
from collections import defaultdict
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path
from statistics import mean, median
import sys

from measure import PROFILE, JOBS, CONTROLS, runs

HERE = Path(__file__).resolve().parent
AUDIT = HERE.parent / "lot-audit/results"
COUNTS = list(csv.DictReader((AUDIT / "counts.csv").read_text().splitlines()))


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def validate(result, key, mode, seed, groups):
    a = result["audit"]
    require(f"{a['snapshot']}/{a['realm']}/{a['budget']}" == JOBS[key], "job")
    require(a["profile_sha256"] == sha256(PROFILE.read_bytes()).hexdigest(), "profile")
    require(
        a["scope"] == "elkardia_plain_head_chest" and a["complete_market"] is False,
        "scope",
    )
    require(
        sum(a["audit"]["reasons"].values()) == a["rows"] == int(COUNTS[key]["rows"]),
        "coverage",
    )
    f = result["frozen"]
    require(
        (f["seed"], f["groups"], f["batch_size"], f["duration_us"], f["width_se"])
        == (seed, groups, 32, 120000000, 2),
        "settings",
    )
    for field in ("feasible", "unique"):
        require(f[field] == int(COUNTS[key][field]), field)
    pred = f["predictions"]
    ids = [p["index"] for p in pred]
    require(
        len(ids) == len(set(ids)) == 5 and min(ids) > 0 and max(ids) < f["unique"],
        "indices",
    )
    require(
        all(p["priority"] >= q["priority"] for p, q in zip(pred, pred[1:])), "priority"
    )
    summary = result["summary"]
    stage = "checked" if mode == "plate" else "control"
    require(
        set(result) == {"frozen", "summary", "audit", stage}
        and summary["stage"] == stage,
        "unexpected stage",
    )
    r = result[stage]
    require((r["seed"], r["groups"]) == (seed, groups), "round")
    ranking = r["ranking"]
    index = {p["index"]: p for p in ranking}
    require(
        len(index) == len(ranking)
        and set(index) == ({0, *ids} if mode == "plate" else set(range(f["unique"]))),
        "coverage of ranking",
    )
    require(
        index[0]["lots"] == [0, 0]
        and index[0]["price"] == index[0]["gain_pct"] == index[0]["se_pp"] == 0,
        "baseline",
    )
    for p in pred:
        row = index[p["index"]]
        require(
            p["price"] == row["price"] and p["lots"] == row["lots"], "changed purchase"
        )
    cutoff = max(p["gain_pct"] - 2 * p["se_pp"] for p in ranking)
    require(
        all(p["gain_pct"] >= q["gain_pct"] for p, q in zip(ranking, ranking[1:])),
        "gain order",
    )
    for i, p in enumerate(ranking):
        require(
            all(isfinite(p[field]) for field in ["dps", "gain_pct", "se", "se_pp"]),
            "finite",
        )
        require(p["dps"] > 0 and min(p["se"], p["se_pp"]) >= 0, "estimate")
        require(
            (i == 0 or p["gain_pct"] + 2 * p["se_pp"] >= cutoff) == p["contender"],
            "contender",
        )
        require(
            0 <= p["price"] <= a["budget"] and (p["price"] == 0) == (p["index"] == 0),
            "price",
        )
        pair = p["vs_pick"]
        if mode == "control":
            require(pair is None, "control reference")
        else:
            require(
                pair["index"] == ids[0]
                and isfinite(pair["gap_pct"])
                and isfinite(pair["se_pp"])
                and pair["se_pp"] >= 0,
                "frozen reference",
            )
    if mode == "plate":
        leader = ranking[0]["index"]
        require(
            leader == summary["leader"] and summary["no_purchase"] == (leader == 0),
            "winner",
        )
        unresolved = any(
            (
                p["vs_pick"]["gap_pct"] + 2 * p["vs_pick"]["se_pp"] >= 0
                if leader == ids[0]
                else p["contender"]
            )
            for p in ranking[1:]
        )
        require(not unresolved and summary["unresolved"] is False, "missing refinement")


def verify(root, switch):
    raw = list(csv.DictReader((root / "time.csv").read_text().splitlines()))
    loaded = {}
    timings = defaultdict(list)
    hashes = []
    for i, (r, spec) in enumerate(zip(raw, runs(switch), strict=True)):
        mode, ids, w, n, seed, groups = spec
        require(
            int(r["run"]) == i
            and r["mode"] == mode
            and r["jobs"] == "+".join(map(str, ids)),
            "schedule",
        )
        require(
            tuple(int(r[f]) for f in ["workers", "resident", "seed", "groups"])
            == (w, n, seed, groups),
            "settings",
        )
        cost = [float(r[f]) for f in ["wall_s", "user_s", "sys_s", "rss_kib"]]
        require(all(isfinite(x) and x > 0 for x in cost), "cost")
        timings[mode, r["jobs"], w, n].append(
            (cost[0], cost[1] + cost[2], cost[3] / 1024)
        )
        for key in ids:
            name = f"{mode}-{key}.json"
            data = (root / name).read_bytes()
            hashes.append(f"{sha256(data).hexdigest()}  {name}")
            x = json.loads(data)
            validate(x, key, mode, seed, groups)
            loaded[mode, key] = x
    require(
        hashes == (root / "runs.sha256").read_text().splitlines(),
        "output hash mismatch",
    )
    return loaded, timings


def audit(base):
    results, times = verify(base / "runs", False)
    extra, other = verify(base / "switch", True)
    require(results["plate", 9] == extra["plate", 9], "switch reproduction")
    close_path = base / "close"
    close = {x.stem: json.loads(x.read_bytes()) for x in close_path.glob("*.json")}
    close["summary"] = close.pop("complete")["jobs"][0]
    validate(close, 12, "plate", 7422719, 16384)
    prior = results["plate", 12]
    require(
        close["audit"] == prior["audit"]
        and close["frozen"] == {**prior["frozen"], "groups": 16384, "seed": 7422719},
        "changed tie-break input",
    )
    require(close["summary"] == prior["summary"], "different tie-break result")
    other_leader = close["checked"]["ranking"][1]["vs_pick"]
    print(
        f"close 12 direct_gap_pct={other_leader['gap_pct']:.6f} se_pp={other_leader['se_pp']:.6f}"
    )
    results.update(extra)
    times.update(other)
    for (mode, ids, w, n), values in times.items():
        wall, cpu, rss = zip(*values)
        print(
            f"{mode} {ids} workers={w} resident={n} n={len(wall)} wall={median(wall):.6f} [{min(wall):.6f},{max(wall):.6f}] cpu={median(cpu):.6f} peak_MiB={max(rss):.3f}"
        )
    errors = []
    for k in [*CONTROLS, 9]:
        screen = results["plate", k]
        full = results["control", k]
        require(screen["audit"] == full["audit"], "raw source mismatch")
        require(
            {**screen["frozen"], "seed": 998731} == full["frozen"],
            "frozen screen differs",
        )
        ranking = full["control"]["ranking"]
        by_id = {p["index"]: p for p in ranking}
        winner = ranking[0]["index"]
        picks = screen["frozen"]["predictions"]
        ids = [p["index"] for p in picks]
        first = screen["summary"]["leader"]
        require(first == winner and winner in [0, *ids], "winner missed")
        nearest = next(p for p in ranking if p["index"] not in [0, *ids])
        for p in screen["checked"]["ranking"]:
            if p["index"]:
                errors.append(abs(p["gain_pct"] - by_id[p["index"]]["gain_pct"]))
        ratio = (
            times["control", str(k), 8, 1][0][0] / times["plate", str(k), 8, 1][0][0]
        )
        print(
            f"{k} count={len(ranking)} winner={winner} prediction={ids.index(winner)+1 if winner else 'equipped'} contenders={sum(p['contender'] for p in ranking)} gap_to_second_pp={ranking[0]['gain_pct']-ranking[1]['gain_pct']:.6f} gap_to_best_outside_pp={ranking[0]['gain_pct']-nearest['gain_pct']:.6f} speedup={ratio:.3f}"
        )
    print(
        f"purchases={len(errors)} absolute_gap_mean_pp={mean(errors):.6f} max_pp={max(errors):.6f}"
    )


if __name__ == "__main__":
    audit(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE)
