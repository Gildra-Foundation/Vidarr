"""Audit archived output without a solver or network. Run from retail-market."""

import csv
from hashlib import sha256
import json
from math import isclose, isfinite, sqrt
from pathlib import Path
from statistics import mean, median
import sys

from record import CONTROLS, GROUPS, HERE, JOBS, PROFILES, SEEDS, schedule

NAMES = ["Elkardia", "MID1", "MID2"]
WEARERS = ["BloodElf81", "Pandaren90", "Dwarf90"]
OMNIUM = [[136822, 1], [136823, 1], [136817, 1], [136818, 1], [136814, 1]]


def require(ok, label):
    if not ok:
        raise ValueError(label)


def table(file):
    with file.open() as f:
        return list(csv.DictReader(f))


def inventory(name):
    rows = table(HERE.parent / name)
    index = {(r["snapshot"], r["realm"], r["wearer"]): r for r in rows}
    require(len(rows) == len(index) == 42, name)
    return index


def check_direct(rows, report, key):
    """Check all reported margins and independent bounds on the paired SE."""
    n = len(rows)
    require(
        report["pair_count"] == n * (n - 1) // 2 <= 15 and report["width_se"] == 3.2,
        key,
    )
    leader = rows[0]
    close = False
    for i, row in enumerate(rows):
        comparison = row["vs_leader"]
        error = comparison["se_dps"]
        require(comparison["index"] == leader["index"], key)
        require(
            isclose(comparison["delta_dps"], row["dps"] - leader["dps"], abs_tol=1e-8),
            key,
        )
        # Triangle and reverse triangle on the centered group vectors.
        require(
            0 <= error <= row["se"] + leader["se"] + 1e-8
            and abs(row["se"] - leader["se"]) <= error + 1e-8,
            key,
        )
        if i == 0:
            require(comparison["delta_dps"] == 0 and error == 0, key)
        else:
            close |= comparison["delta_dps"] + report["width_se"] * error >= 0
    require(report["unresolved"] is close, key)
    return close


def check_bands(rows, pick, width, unresolved, key, direct=None):
    """Reconstruct the Rust one-place standings and the extra work decision."""
    threshold = max(r["gain_pct"] - width * r["se_pp"] for r in rows)
    for i, row in enumerate(rows):
        eligible = i == 0 or row["gain_pct"] + width * row["se_pp"] >= threshold
        require(row["contender"] is eligible, key)
        pair = row["vs_pick"]
        if pick is None:
            require(pair is None, key)
            continue
        require(pair is not None and pair["index"] == pick["index"], key)
        require(
            0 <= pair["se_pp"] < float("inf")
            and isclose(
                pair["gap_pct"], 100 * (row["dps"] / pick["dps"] - 1), abs_tol=1e-8
            ),
            key,
        )
    if pick is None:
        return
    if rows[0]["index"] == pick["index"]:
        close = any(
            t["vs_pick"]["gap_pct"] + width * t["vs_pick"]["se_pp"] >= 0
            for t in rows[1:]
        )
    else:
        close = any(t["contender"] for t in rows[1:])
    if direct is not None:
        require(direct["fixed_reference_unresolved"] is close, key)
        close = check_direct(rows, direct, key)
    else:
        require(all("vs_leader" not in row for row in rows), key)
    require(unresolved is close, key)


def verify_row(
    r, i, j, mode, trace, caps, *, profiles=PROFILES, seeds=SEEDS, groups=GROUPS
):
    name, realm, budget = JOBS[i].split("/")
    key = (name, realm, WEARERS[j])
    facts, shape = trace[key], caps[key]
    actor, a, forecast, meta = (r[x] for x in ["actor", "audit", "frozen", "summary"])
    digest = sha256(profiles[j].read_bytes()).hexdigest()
    require(a["profile_sha256"] == digest == actor["profile_sha256"], key)
    require(
        (actor["level"], actor["race"], actor["branch"])
        == [
            (81, "blood_elf", "Thane"),
            (90, "pandaren", "Slayer"),
            (90, "dwarf", "Slayer"),
        ][j],
        key,
    )
    require(actor["excluded_omnium"] == (OMNIUM if j == 2 else []), key)
    require(
        not actor["gear_effects"] and not actor["preserve_replaced_enhancements"], key
    )
    require(
        not a["complete_market"]
        and (a["snapshot"], a["realm"], a["budget"]) == (name, int(realm), int(budget)),
        key,
    )
    audit = a["audit"]
    require(sum(audit["reasons"].values()) == a["rows"] == int(facts["rows"]), key)
    require(audit["distinct_inputs"] == int(facts["variants"]), key)
    for reason in ["required_level", "head", "chest"]:
        require(audit["reasons"].get(reason, 0) == int(facts[reason]), key)
    require(
        forecast["width_se"] == 2
        and forecast["seed"] == seeds[mode]
        and forecast["groups"] == groups
        and forecast["duration_us"] == 120_000_000,
        key,
    )
    for field in ("unique", "feasible"):
        require(forecast[field] == int(shape[field]), key)
    ids = {x["index"] for x in forecast["predictions"]}
    require(
        len(ids) == len(forecast["predictions"]) == 5
        and all(0 < x < forecast["unique"] for x in ids),
        key,
    )
    stage = meta["stage"]
    if mode == "control":
        require(stage == "control", key)
    else:
        require(
            stage in {"checked", "refined"}
            and (stage == "refined") == ("refined" in r),
            key,
        )
        require(
            meta["leader"] == r[stage]["ranking"][0]["index"]
            and meta["no_purchase"] == (meta["leader"] == 0),
            key,
        )
    # Older reports used a fixed fourfold confirmation. Newer pilots
    # commit to a length before any fresh groups are drawn. Reconstruct
    # both the decision to continue and the depth from every paired gap.
    next_groups = 4 * groups
    pilot = r.get("checked", {})
    policy = pilot.get("contrasts", {})
    if "next_groups" in policy:
        factor = 0
        for row in pilot["ranking"][1:]:
            g = row["vs_leader"]
            gap, se = -g["delta_dps"], g["se_dps"]
            require(isfinite(gap) and gap >= 0 and isfinite(se) and se >= 0, key)
            if gap <= 3.2 / sqrt(2) * se:
                factor = 4
            elif gap <= 3.2 * se:
                factor = max(factor, 2)
        next_groups = groups * factor if factor else None
        require(
            policy["next_groups"] == next_groups
            and (stage == "refined") == bool(factor),
            key,
        )
    for step in (["checked", "refined"] if stage == "refined" else [stage]):
        result = r[step]
        if step == "refined":
            require(
                result["seed"]
                == (seeds["plate"] + groups * (0x9E3779B97F4A7C15 << 32)) % 2**64
                and result["seed"] not in seeds.values()
                and result["groups"] == next_groups
                and "next_groups" not in result.get("contrasts", {}),
                key,
            )
        else:
            require(result["seed"] == seeds[mode] and result["groups"] == groups, key)
        rows = result["ranking"]
        index = {v["index"]: v for v in rows}
        require(
            len(index) == len(rows)
            and index.keys()
            == (set(range(forecast["unique"])) if mode == "control" else ids | {0}),
            key,
        )
        require(index[0]["lots"] == [0, 0] and index[0]["price"] == 0, key)
        require(all(x["dps"] >= y["dps"] for x, y in zip(rows, rows[1:])), key)
        for t in rows:
            require(
                0 < t["dps"] < float("inf")
                and 0 <= t["se"] < float("inf")
                and isfinite(t["se_pp"])
                and t["se_pp"] >= 0
                and 0 <= t["price"] <= int(budget),
                key,
            )
            require(
                isclose(
                    t["gain_pct"], 100 * (t["dps"] / index[0]["dps"] - 1), abs_tol=1e-8
                ),
                key,
            )
        for x in forecast["predictions"]:
            require(all(x[f] == index[x["index"]][f] for f in ["price", "lots"]), key)
        check_bands(
            rows,
            None if step == "control" else index[forecast["predictions"][0]["index"]],
            forecast["width_se"],
            True if step != stage else meta.get("unresolved"),
            key,
            result.get("contrasts"),
        )
    return r[stage]["ranking"]


def check(
    root,
    out,
    *,
    profiles=PROFILES,
    series=schedule,
    seeds=SEEDS,
    controls=CONTROLS,
    caps=None,
):
    trace = inventory("party-intake/rows.csv")
    if caps is None:
        caps = inventory("party-prepared/markets.csv")
    times = table(root / "time.csv")
    costs = [
        json.loads(line) for line in (root / "resources.jsonl").read_text().splitlines()
    ]
    clocks = {}
    actors = {}
    full = {}
    for run, ((mode, jobs, active), timing, cost) in enumerate(
        zip(series(), times, costs, strict=True)
    ):
        ids = "+".join(map(str, jobs))
        require(
            (
                int(timing["run"]),
                timing["mode"],
                timing["jobs"],
                int(timing["resident"]),
            )
            == (run, mode, ids, active),
            run,
        )
        path = root / f"{mode}-{ids}.json"
        data = path.read_bytes()
        require(sha256(data).hexdigest() == timing["digest"], path)
        rows = json.loads(data)
        memory = cost["resources"]
        require(
            cost["run"] == run
            and memory["preparations"] == memory["markets"] == len(jobs),
            run,
        )
        require(memory["wearer_views"] == len(rows) == 3 * len(jobs), run)
        require(memory["prepared_bytes"] <= memory["reserved_prepared_bytes"], run)
        require(
            memory["shared_bytes"] + max(memory["request_bytes"])
            <= memory["limit_bytes"],
            run,
        )
        require(
            not cost["complete"]["complete_market"]
            and cost["complete"]["jobs"] == [r["summary"] for r in rows],
            run,
        )
        clocks.setdefault((mode, ids, active), []).append(
            (
                float(timing["wall_s"]),
                float(timing["user_s"]) + float(timing["sys_s"]),
                int(timing["rss_kib"]) / 1024,
            )
        )
        for k, r in enumerate(rows):
            i, j = jobs[k // 3], k % 3
            verify_row(r, i, j, mode, trace, caps, profiles=profiles, seeds=seeds)
            if mode == "plate":
                require(actors.setdefault((i, j), r) == r, (i, j, "changed result"))
            else:
                p = actors[i, j]
                require(
                    p["actor"] == r["actor"]
                    and p["audit"] == r["audit"]
                    and p["frozen"] == {**r["frozen"], "seed": seeds["plate"]},
                    (i, j, "changed inputs"),
                )
                full[i, j] = r["control"]["ranking"]
    for key, series in clocks.items():
        wall, cpu, rss = zip(*series)
        print(
            *key,
            "n",
            len(wall),
            f"wall {median(wall):.6f} [{min(wall):.6f},{max(wall):.6f}] cpu {median(cpu):.6f} peak_MiB {max(rss):.3f}",
        )
    for j in range(3):
        counts = [actors[i, j]["summary"] for i in range(14)]
        print(
            NAMES[j],
            "buy",
            sum(not s["no_purchase"] for s in counts),
            "refined",
            sum(s["stage"] == "refined" for s in counts),
            "unresolved",
            sum(s["unresolved"] for s in counts),
        )
    require(len(actors) == 42 and len(full) == 9, "coverage")
    diffs = []
    decisions = hits = positive = total = best_agreements = 0
    with out.open("w") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(
            "job profile count predicted winner best_purchase rank_in_five gain_pct gain_se_pp best_outside_pct positive gain_mae_pp max_abs_pp regret_pp".split()
        )
        for i in controls:
            plate, control = (clocks[m, str(i), 3][0][0] for m in ("plate", "control"))
            print(JOBS[i], f"speedup {control/plate:.3f}")
            for j in range(3):
                p = actors[i, j]
                ranked = p[p["summary"]["stage"]]["ranking"]
                predicted = p["summary"]["leader"]
                ids = [r["index"] for r in p["frozen"]["predictions"]]
                control_rows = full[i, j]
                lookup = {r["index"]: r for r in control_rows}
                actual = control_rows[0]["index"]
                best = next(r for r in control_rows if r["index"])
                position = (
                    ids.index(best["index"]) + 1 if best["index"] in ids else None
                )
                outside = next(
                    r for r in control_rows if r["index"] and r["index"] not in ids
                )
                for r in ranked:
                    require(
                        all(lookup[r["index"]][k] == r[k] for k in ["lots", "price"]),
                        (i, j, "cart"),
                    )
                errors = [
                    abs(r["gain_pct"] - lookup[r["index"]]["gain_pct"])
                    for r in ranked
                    if r["index"]
                ]
                diffs.extend(errors)
                total += len(lookup)
                decisions += predicted == actual
                hits += position is not None
                positive += actual != 0
                best_agreements += best["index"] == next(
                    r["index"] for r in ranked if r["index"]
                )
                writer.writerow(
                    [
                        i,
                        NAMES[j],
                        len(lookup),
                        predicted,
                        actual,
                        best["index"],
                        position,
                        best["gain_pct"],
                        best["se_pp"],
                        outside["gain_pct"],
                        sum(r["gain_pct"] > 0 for r in control_rows),
                        mean(errors),
                        max(errors),
                        lookup[actual]["gain_pct"] - lookup[predicted]["gain_pct"],
                    ]
                )
    print(
        "full",
        total,
        "positive_winners",
        positive,
        "same_decision",
        decisions,
        "best_buy_in_five",
        hits,
        "same_best_buy",
        best_agreements,
    )
    print("purchases", len(diffs), f"mae_pp {mean(diffs):.6f} max_pp {max(diffs):.6f}")


if __name__ == "__main__":
    check(Path(sys.argv[1]), Path(sys.argv[2]))
