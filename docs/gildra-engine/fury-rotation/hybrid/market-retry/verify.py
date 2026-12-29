"""Recompute paired decisions and every change against the previous engine."""

import csv
from hashlib import sha256
import json
from pathlib import Path
from statistics import mean
import sys
from replay import cases, r
import validate as v
from validate import original as check, require


def result(path, key, mode):
    with (path / "time.csv").open() as stream:
        (clock,) = csv.DictReader(stream)
    record = json.loads((path / "resources.jsonl").read_bytes())
    raw = (path / f"{mode}-{key}.json").read_bytes()
    require(clock["digest"] == sha256(raw).hexdigest(), "hash")
    require(
        (clock["jobs"], clock["mode"], clock["run"], clock["resident"])
        == (key, mode, "0", "3"),
        "timing",
    )
    info = record["resources"]
    require(info["profiles"] == 3 and info["limit_bytes"] == 160 * 2**20, "budget")
    rows = json.loads(raw)
    require(len(rows) == 3 * len(key.split("+")), "rows")
    require(
        record["complete"]["jobs"] == [row["summary"] for row in rows]
        and not record["complete"]["complete_market"],
        "decisions",
    )
    print(
        path.name,
        "n",
        len(rows),
        f"wall {float(clock['wall_s']):.3f} CPU {float(clock['user_s'])+float(clock['sys_s']):.3f} peak_MiB {int(clock['rss_kib'])/1024:.3f}",
    )
    return rows


def analyze(root, out):
    log = csv.writer(out, lineterminator="\n")
    log.writerow(
        "gear request actor step rows changed_dps max_abs_dps max_abs_pp leader_before leader_after uncertain_before uncertain_after".split()
    )
    trace = check.inventory("party-intake/rows.csv")
    key = "+".join(map(str, range(14)))
    for name, case, archive in cases():
        caps = check.inventory("party-prepared/markets.csv")
        if name == "equipped":
            bounds = check.inventory("equipped-budget/bounds.csv")
            for k in caps:
                caps[k]["unique"] = bounds[k]["changed"]
        plate = result(root / name, key, "plate")
        j = case.CONTROLS[0]
        control = result(root / (name + "-control"), str(j), "control")
        for mode, lines, part in [("plate", plate, key), ("control", control, str(j))]:
            old = json.loads((archive / f"{mode}-{part}.json").read_bytes())
            stats = [[] for _ in range(3)]
            for idx, (p, q) in enumerate(zip(old, lines, strict=True)):
                job = idx // 3 if mode == "plate" else j
                a = idx % 3
                for field in ("actor", "audit", "frozen"):
                    require(p[field] == q[field], field)
                if name == "equipped":
                    v.owned(q["actor"], a)
                check.verify_row(
                    q,
                    job,
                    a,
                    mode,
                    trace,
                    caps,
                    profiles=case.PROFILES,
                    seeds=case.SEEDS,
                )
                if a == 0:
                    require(p == q, "Thane")
                require(p.keys() == q.keys(), "changed work")
                for step in ("control", "checked", "refined"):
                    if step not in p:
                        continue
                    before = p[step]["ranking"]
                    after = q[step]["ranking"]
                    lookup = {s["index"]: s for s in before}
                    require(lookup.keys() == {s["index"] for s in after}, "ids")
                    for s in after:
                        require(
                            all(
                                s[f] == lookup[s["index"]][f] for f in ("lots", "price")
                            ),
                            "purchase",
                        )
                    delta = [
                        (
                            abs(s["dps"] - lookup[s["index"]]["dps"]),
                            abs(s["gain_pct"] - lookup[s["index"]]["gain_pct"]),
                        )
                        for s in after
                    ]
                    stats[a].extend(delta)
                    log.writerow(
                        [
                            name,
                            job,
                            check.NAMES[a],
                            step,
                            len(delta),
                            sum(d > 0 for d, _ in delta),
                            max(d for d, _ in delta),
                            max(e for _, e in delta),
                            before[0]["index"],
                            after[0]["index"],
                            p["summary"].get("unresolved"),
                            q["summary"].get("unresolved"),
                        ]
                    )
            print(
                mode,
                "same_summaries",
                sum(p["summary"] == q["summary"] for p, q in zip(old, lines)),
                "same_top",
                sum(
                    p[p["summary"]["stage"]]["ranking"][0]["index"]
                    == q[q["summary"]["stage"]]["ranking"][0]["index"]
                    for p, q in zip(old, lines)
                ),
            )
            for actor, deltas in zip(check.NAMES, stats):
                print(
                    actor,
                    "rows",
                    len(deltas),
                    "changed",
                    sum(x > 0 for x, _ in deltas),
                    f"max_DPS {max(x for x,_ in deltas):.8f} max_pp {max(x for _,x in deltas):.8f}",
                )
        diffs = []
        for a, q in enumerate(control):
            p = plate[3 * j + a]
            lookup = {s["index"]: s for s in q["control"]["ranking"]}
            chosen = p[p["summary"]["stage"]]["ranking"]
            require(p["actor"] == q["actor"] and p["audit"] == q["audit"], "inputs")
            require(
                p["frozen"] == dict(q["frozen"], seed=case.SEEDS["plate"]), "freeze"
            )
            for s in chosen:
                if s["index"]:
                    full = lookup[s["index"]]
                    require(
                        s["lots"] == full["lots"] and s["price"] == full["price"],
                        "cart",
                    )
                    diffs.append(abs(s["gain_pct"] - full["gain_pct"]))
            purchase = next(i for i in lookup if i)
            print(
                "realm",
                q["audit"]["realm"],
                check.NAMES[a],
                "winner",
                next(iter(lookup)),
                "prediction",
                chosen[0]["index"],
                "best_in_five",
                int(purchase in [s["index"] for s in chosen]),
            )
        print(
            "purchases", len(diffs), f"mae_pp {mean(diffs):.6f} max_pp {max(diffs):.6f}"
        )


if __name__ == "__main__":
    with Path(sys.argv[2]).open("w") as out:
        analyze(Path(sys.argv[1]), out)
