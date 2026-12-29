"""Reconstruct the four profiles and independently check the paired market records."""

import csv
from hashlib import sha256
import json
from math import hypot, isfinite
from pathlib import Path
from statistics import median, mean
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from market import ORDER, TRIALS, generate, replay

need = replay.require


def raw(folder, filename="runs.jsonl", schedule=ORDER):
    data = {}
    logs = [json.loads(line) for line in (folder / filename).read_text().splitlines()]
    for (label, workers), log in zip(schedule, logs, strict=True):
        mode = TRIALS[label][0]
        body = (folder / f"{label}.json").read_bytes()
        rows = json.loads(body)
        info = log["resources"]
        need(
            (label, mode, workers) == (log["label"], log["mode"], log["workers"])
            and log["digest"] == sha256(body).hexdigest()
            and log["complete"]
            == dict(
                complete_market=False,
                scope=replay.SCOPE,
                jobs=[row["summary"] for row in rows],
            )
            and info["profiles"]
            == info["wearer_views"]
            == len(rows)
            == len(info["workers"])
            == 4
            and info["markets"] == info["captures"] == info["preparations"] == 1
            and info["limit_bytes"] == (192 << 20)
            and all(0 < n <= workers for n in info["workers"])
            and 0 < log["max_rss_kib"] <= 192 * 1024
            and all(isfinite(float(log[k])) for k in ("wall_s", "user_s", "sys_s"))
            and all(
                len(log[k]) == 3 and all(isfinite(x) and x >= 0 for x in log[k])
                for k in ("load_before", "load_after")
            )
            and float(log["wall_s"]) > 0
            and float(log["user_s"]) > 0
            and float(log["sys_s"]) >= 0,
            label,
        )
        data[label] = rows
    return data, logs


def check_scores(key, plate, control, label, lots, classes):
    first = plate["frozen"]
    full = control["frozen"]
    need(first["priority_model"] == "enrage" and "priority_model" not in full, key)
    # Control mode ranks the entire universe and stores a separate default priority list.
    # Check its own list against its unmodified exhaustive ranking first.
    lookup = {r["index"]: r for r in control["control"]["ranking"]}
    picks = full["predictions"]
    need(
        len(picks) == len({r["index"] for r in picks}) == 5
        and all(
            p["index"] in lookup
            and p["index"] > 0
            and isfinite(p["priority"])
            and all(p[k] == lookup[p["index"]][k] for k in ("price", "lots"))
            for p in picks
        )
        and all(x["priority"] >= y["priority"] for x, y in zip(picks, picks[1:])),
        key,
    )
    # identity-replay expects one shared frozen shortlist. Project only the two
    # priority fields so its checks validate enrage carts in both raw rankings.
    shared = dict(full, predictions=first["predictions"], priority_model="enrage")
    _, seed, groups = TRIALS[label]
    replay.verify(
        plate,
        dict(control, frozen=shared),
        groups,
        lots,
        classes,
        key,
        plate_seed=seed,
        control_groups=TRIALS["control"][2],
    )
    return plate[plate["summary"]["stage"]]["ranking"]


def pairs(name, series, left, right):
    by_id = {x["index"]: x for x in right}
    for x in left:
        y = by_id[x["index"]]
        diff = x["gain_pct"] - y["gain_pct"]
        se = hypot(x["se_pp"], y["se_pp"])
        yield dict(
            profile=name,
            series=series,
            index=x["index"],
            leader_a=int(x is left[0]),
            leader_b=int(y is right[0]),
            dps_a=x["dps"],
            half95_a=1.96 * x["se"],
            dps_b=y["dps"],
            half95_b=1.96 * y["se"],
            gain_a=x["gain_pct"],
            gain_b=y["gain_pct"],
            delta_pp=diff,
            se_pp=se,
            outside=int(abs(diff) > 1.96 * se),
        )


def audit(folder):
    data, logs = raw(folder)
    base = replay.BASE
    kits = json.loads((base / "independent-gear/kits.json").read_bytes())
    proofs = {
        x["key"]: x["proof"]
        for group in json.loads((base / "independent-gear/scan.json").read_bytes())
        for x in group
        if "key" in x
    }
    trace = replay.inventory("party-intake/rows.csv")
    shape = replay.inventory("party-prepared/markets.csv")
    digest, lots, classes = replay.market()
    summary = []
    intervals = []
    need(len({trial[1] for trial in TRIALS.values()}) == 4, "seeds")
    with TemporaryDirectory() as work, patch.object(replay, "INPUT", Path(work)):
        for i, case in enumerate(generate(Path(work))):
            key, kit = case["profile"], case["kit"]
            plate, control = data["plate"][i], data["control"][i]
            replay.check_input(
                case, plate, kits[kit], proofs[kit], digest, len(lots), trace, shape
            )
            need(plate["frozen"]["unique"] == {"81": 19, "90": 30}[case["level"]], key)
            results = {}
            for label in ("plate", "deep_a", "deep_b"):
                row = data[label][i]
                _, seed, n = TRIALS[label]
                need(row["frozen"] == dict(plate["frozen"], seed=seed, groups=n), key)
                results[label] = check_scores(key, row, control, label, lots, classes)
            left, right = results["plate"], control["control"]["ranking"]
            a, b = results["deep_a"], results["deep_b"]
            summary.append(
                dict(
                    **replay.summarize(case, plate, control),
                    sha256=case["sha256"],
                    dps=left[0]["dps"],
                    control_dps=right[0]["dps"],
                    leader_gap_pct=100 * (left[0]["dps"] / right[0]["dps"] - 1),
                    deep_a=a[0]["index"],
                    deep_b=b[0]["index"],
                    deep_unresolved=sum(
                        data[k][i]["summary"]["unresolved"]
                        for k in ("deep_a", "deep_b")
                    ),
                )
            )
            intervals.extend(pairs(key, "plate_control", left, right))
            intervals.extend(pairs(key, "deep_a_b", a, b))
        for i in (0, 2):
            for label in ("plate", "control"):
                a, b = data[label][i : i + 2]
                need(
                    a["frozen"]["predictions"] != b["frozen"]["predictions"]
                    and a[a["summary"]["stage"]]["ranking"]
                    != b[b["summary"]["stage"]]["ranking"],
                    label,
                )
    return summary, intervals, logs


def write_csv(path, rows):
    with path.open("x") as f:
        out = csv.DictWriter(f, rows[0], lineterminator="\n")
        out.writeheader()
        out.writerows(rows)


def report(folder, out):
    summary, intervals, logs = audit(folder)
    if (folder / "recheck.jsonl").is_file():
        _, checks = raw(folder, "recheck.jsonl", ORDER[:2])
        for log in checks:
            print(
                "recheck",
                log["mode"],
                "MATCH",
                "wall",
                log["wall_s"],
                "CPU",
                round(float(log["user_s"]) + float(log["sys_s"]), 5),
                "MiB",
                round(log["max_rss_kib"] / 1024, 4),
            )
    write_csv(out / "summary.csv", summary)
    write_csv(out / "intervals.csv", intervals)
    print("profiles", len(summary), "unique", sum(x["unique"] for x in summary))
    for k in (
        "top5_purchase",
        "leader_match",
        "outside_contenders",
        "unresolved",
        "deep_unresolved",
    ):
        print(k, sum(x[k] for x in summary))
    print(
        "same leader on both deep seeds and control",
        sum(x["deep_a"] == x["deep_b"] == x["control_leader"] for x in summary),
    )
    for series in ("plate_control", "deep_a_b"):
        rows = [x for x in intervals if x["series"] == series and x["index"]]
        errors = [abs(x["delta_pp"]) for x in rows]
        print(
            series,
            len(rows),
            "MAE",
            round(mean(errors), 6),
            "max",
            round(max(errors), 6),
            "over_0.2",
            sum(e > 0.2 for e in errors),
            "outside_95",
            sum(x["outside"] for x in rows),
        )
    for label, w in dict.fromkeys(ORDER):
        group = [x for x in logs if (x["label"], x["workers"]) == (label, w)]
        walls = [float(x["wall_s"]) for x in group]
        cpu = [float(x["user_s"]) + float(x["sys_s"]) for x in group]
        print(
            label,
            w,
            len(group),
            "wall min med max",
            *[round(v, 5) for v in (min(walls), median(walls), max(walls))],
            "median CPU",
            round(median(cpu), 5),
            "peak MiB",
            round(max(x["max_rss_kib"] for x in group) / 1024, 4),
        )


if __name__ == "__main__":
    report(Path(sys.argv[1]), Path(sys.argv[2]))
