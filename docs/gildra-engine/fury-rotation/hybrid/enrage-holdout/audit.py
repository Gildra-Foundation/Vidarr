"""Reconcile each forecast cart with the full control and the pinned auctions."""

from math import isclose
import csv
import json
from pathlib import Path
import sys
from run import HERE, METHODS, PROFILES, SEEDS, cases, digest, frozen, need

sys.path.insert(0, str(HERE.parent / "identity-replay"))
import compare as source


def verify_case(pair, case, ref, groups, seed):
    job, profile, physical = case
    source.SNAPSHOT, source.REALM, source.BUDGET = job.split("/")
    market_sha, lots, classes = source.market()
    audit, baseline, control = ref["audit"], ref["frozen"], ref["control"]
    profile_sha = digest(PROFILES / profile)
    need(
        profile_sha == audit["profile_sha256"] == ref["actor"]["profile_sha256"]
        and not ref["actor"]["excluded_omnium"]
        and audit["digest"] == market_sha
        and f'{audit["snapshot"]}/{audit["realm"]}/{audit["budget"]}' == job
        and audit["scope"] == source.SCOPE
        and audit["complete_market"] is False
        and audit["rows"]
        == physical
        == len(lots)
        == sum(audit["audit"]["reasons"].values()),
        profile,
    )
    need(
        baseline["seed"] == seed == control["seed"]
        and baseline["groups"] == groups == control["groups"]
        and baseline["duration_us"] == 120_000_000
        and baseline["batch_size"] == 32
        and baseline["width_se"] == 2,
        "control window",
    )
    full = control["ranking"]
    n = len(full)
    indexed = {v["index"]: v for v in full}
    need(
        6 < n == baseline["unique"] <= baseline["feasible"]
        and set(indexed) == set(range(n))
        and len({tuple(v["lots"]) for v in full}) == n
        and all(a["dps"] >= b["dps"] for a, b in zip(full, full[1:])),
        "incomplete control",
    )
    for v in full:
        source.check_cart(v, lots, classes, profile)
        need(
            0 < v["dps"] < float("inf")
            and 0 <= v["se"] < float("inf")
            and 0 <= v["se_pp"] < float("inf")
            and isclose(
                v["gain_pct"], 100 * (v["dps"] / indexed[0]["dps"] - 1), abs_tol=1e-8
            ),
            "DPS or SE",
        )
        source.check_error(v, indexed[0], v["se_pp"], None, profile)
    source.check_bands(full, None, baseline["width_se"], None, profile)
    leader = full[0]
    buys = [v for v in full if v["index"]]
    best = buys[0]

    # The joint covariance of both gains is not recorded. Even with perfect
    # anticorrelation the SE of a difference cannot exceed the sum of SEs.
    def upper(rival, reference=leader):
        return (
            rival["gain_pct"]
            - reference["gain_pct"]
            + 3.2 * (rival["se_pp"] + reference["se_pp"])
        )

    def ids(values):
        return " ".join(map(str, values))

    gold = [r["index"] for r in buys[:5]]
    row = dict(
        job=job,
        profile=profile,
        groups=groups,
        feasible=baseline["feasible"],
        unique=n,
        leader=leader["index"],
        purchase=best["index"],
        dps=leader["dps"],
        se_dps=leader["se"],
        gain_pp=leader["gain_pct"],
        se_pp=leader["se_pp"],
        top5=ids(gold),
        runner=full[1]["index"],
        gap_pp=leader["gain_pct"] - full[1]["gain_pct"],
        contenders=sum(v["contender"] for v in full),
        rival_upper_pp=max(map(upper, full[1:])),
        purchase_upper_pp=max(upper(v, best) for v in buys[1:]),
    )
    for mode, s in zip(METHODS, pair, strict=True):
        need(
            (s["job"], s["profile"], s["digest"], s["feasible"])
            == (job, profile_sha, market_sha, baseline["feasible"]),
            mode,
        )
        scores = s["scores"]
        need(
            len(scores) == len(s["carts"]) == n
            and all(0 < x < float("inf") for x in scores),
            mode,
        )
        for i, v in indexed.items():
            need(s["carts"][i] == [v["price"], v["lots"]], (mode, i))
        order = sorted(range(1, n), key=lambda i: (-scores[i], i))
        need(order == s["order"], "order")
        top = order[:5]
        if mode == "fixed":
            for i, p in zip(top, baseline["predictions"], strict=True):
                need(
                    i == p["index"]
                    and isclose(scores[i], p["priority"], rel_tol=1e-14)
                    and s["carts"][i] == [p["price"], p["lots"]],
                    "baseline forecast",
                )
        selected = {0, *top}
        chosen = next(v for v in full if v["index"] in selected)
        outside = max(
            (v for v in full if v["index"] not in selected),
            key=lambda v: upper(v, chosen),
        )
        row.update(
            {
                mode + "_" + k: v
                for k, v in dict(
                    ids=ids(top),
                    hit=int(leader["index"] in selected),
                    buy_hit=int(best["index"] in top),
                    rank=order.index(best["index"]) + 1,
                    overlap=len(set(top) & set(gold)),
                    best_checked=chosen["index"],
                    loss_pp=leader["gain_pct"] - chosen["gain_pct"],
                    outsider=outside["index"],
                    outside_upper_pp=upper(outside, chosen),
                ).items()
            }
        )
    row["between"] = len(set(pair[0]["order"][:5]) & set(pair[1]["order"][:5]))
    return row


def verify(out):
    lock = frozen(out)
    costs = list(csv.DictReader((out / "control.csv").read_text().splitlines()))
    orders = [
        list(map(json.loads, (out / f"{m}.jsonl").read_text().splitlines()))
        for m in METHODS
    ]
    all_cases = list(cases())
    need(all(len(v) == len(all_cases) == 4 for v in orders), "case count")
    for j, (region, cost) in enumerate(zip(SEEDS, costs, strict=True)):
        seed = SEEDS[region]
        groups = {"eu": 192, "us": 384}[region]
        path = out / f"control-{region}.json"
        need(
            digest(path) == cost["digest"]
            and cost["frozen"] == lock
            and region == cost["region"]
            and int(cost["seed"]) == seed
            and int(cost["groups"]) == groups
            and all(
                0 < float(cost[k]) < float("inf")
                for k in ("wall_s", "user_s", "sys_s", "rss_kib")
            ),
            region,
        )
        batch = json.loads(path.read_bytes())
        m = batch["resources"]
        limit = m["limit_bytes"] - m["shared_bytes"]
        serial = sum(m["request_bytes"]) > limit
        need(
            batch["complete"]
            == dict(
                scope=source.SCOPE,
                complete_market=False,
                jobs=[{"stage": "control"}] * 2,
            )
            and m["profiles"] == m["wearer_views"] == len(batch["actors"]) == 2
            and m["workers"] == ([8, 8] if serial else [4, 4])
            and m["captures"] == m["preparations"] == m["markets"] == 1
            and max(m["request_bytes"]) <= limit
            and m["limit_bytes"] == 192 << 20,
            "resources",
        )
        for offset, actor in enumerate(batch["actors"]):
            i = j * 2 + offset
            yield verify_case([v[i] for v in orders], all_cases[i], actor, groups, seed)


def summary(rows):
    for k in ("feasible", "unique", "between"):
        print(k, sum(v[k] for v in rows))
    for k in ("rival_upper_pp", "purchase_upper_pp"):
        print("unresolved", k, sum(v[k] >= 0 for v in rows))
    for mode in METHODS:
        for k in ("hit", "buy_hit", "overlap"):
            print(mode, k, sum(v[mode + "_" + k] for v in rows))
        print(mode, "first", sum(v[mode + "_rank"] == 1 for v in rows))
        print(mode, "maximum loss pp", max(v[mode + "_loss_pp"] for v in rows))
        print(
            mode,
            "outside unresolved",
            sum(v[mode + "_outside_upper_pp"] >= 0 for v in rows),
        )


if __name__ == "__main__":
    rows = list(verify(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "runs"))
    if len(sys.argv) > 2:
        summary(rows)
    else:
        writer = csv.DictWriter(sys.stdout, rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
