"""Audit one pair of persisted market decisions without assuming the winners agree."""

from math import isclose, isfinite


def need(valid, context):
    if not valid:
        raise ValueError(context)


def score(row, label):
    values = [row[k] for k in ("dps", "se", "gain_pct", "se_pp")]
    need(
        all(map(isfinite, values))
        and values[0] > 0
        and values[1] >= 0
        and values[3] >= 0,
        label,
    )
    return {k: v for k, v in row.items() if k not in ("contender", "vs_leader")}


def check_final(row, expected, seed, groups, label):
    last = row["final"]
    summary = row["summary"]
    rows = last["ranking"]
    width = last["contrasts"]["width_se"]
    need(last["seed"] == seed and last["groups"] == groups and width == 3.3, label)
    need(
        len(rows) == len(expected) and set(expected) == {v["index"] for v in rows},
        label,
    )
    need(last["contrasts"]["pair_count"] == len(rows) * (len(rows) - 1) // 2, label)
    leader = rows[0]
    pick = row["frozen"]["predictions"][0]["index"]
    unclear = False
    for i, x in enumerate(rows):
        g = x["vs_leader"]
        need(g["index"] == leader["index"], label)
        need(x["vs_pick"]["index"] == pick, label)
        need(isclose(g["delta_dps"], x["dps"] - leader["dps"], abs_tol=1e-8), label)
        need(
            abs(x["se"] - leader["se"]) - 1e-8
            <= g["se_dps"]
            <= x["se"] + leader["se"] + 1e-8
            and g["se_dps"] >= 0,
            label,
        )
        if i:
            need(rows[i - 1]["dps"] >= x["dps"], label)
            unclear |= -g["delta_dps"] <= width * g["se_dps"]
        else:
            need(g["se_dps"] == 0 and g["delta_dps"] == 0, label)
    need(
        summary["leader"] == leader["index"]
        and summary["no_purchase"] is (leader["index"] == 0),
        label,
    )
    need(
        summary["stage"] == "final"
        and summary["unresolved"] is unclear
        and last["contrasts"]["unresolved"] is unclear,
        label,
    )
    return {x["index"]: score(x, label) for x in rows}


def compare(full, focus, n, depth, seed):
    where = (full["actor"]["race"], full["actor"]["level"], full["audit"]["realm"])
    frozen = full["frozen"]
    need(
        frozen["seed"] == seed
        and frozen["groups"] == n
        and frozen["final_groups"] == depth
        and frozen["final_offset"] == 5 * n
        and frozen["direct_width_se"] == 3.3,
        where,
    )
    need(focus["frozen"] == dict(frozen, focus_final=True), where)
    for k in ("actor", "audit", "checked", "refined"):
        need(full.get(k) == focus.get(k), where)
    ids = {0, *(r["index"] for r in frozen["predictions"])}
    for stage in ("checked", "refined"):
        if stage in full:
            batch = full[stage]
            need(
                len(ids) == len(batch["ranking"])
                and {r["index"] for r in batch["ranking"]} == ids,
                where,
            )
    if "final" not in full:
        need(
            "focus" not in focus
            and "final" not in focus
            and full["summary"] == focus["summary"],
            where,
        )
        need(
            full["summary"]["stage"] in ("checked", "refined")
            and not full["summary"]["unresolved"],
            where,
        )
        return None
    r = full["refined"]
    need(
        r["groups"] in (2 * n, 4 * n) and r["contrasts"]["next_groups"] == depth, where
    )
    pick = frozen["predictions"][0]["index"]
    leader = r["ranking"][0]["index"]
    keep = {0, pick, leader}
    excluded = []
    close = 0
    for x in r["ranking"][1:]:
        gap = x["vs_leader"]
        need(gap["index"] == leader, where)
        if -gap["delta_dps"] <= 3.3 * gap["se_dps"]:
            keep.add(x["index"])
            close += 1
        elif x["index"] not in keep:
            excluded.append(x["index"])
    need(close > 0 and keep.union(excluded) == ids, where)
    need(
        focus["focus"]
        == dict(
            leader=leader,
            retained=sorted(keep),
            excluded=excluded,
            groups=depth,
            width_se=3.3,
        ),
        where,
    )
    need(
        focus["final"]["scope"] == "retained_finalists"
        and focus["summary"]["retained_count"] == len(keep),
        where,
    )
    origin = (seed + 5 * n * (0x9E3779B97F4A7C15 << 32)) % (1 << 64)
    old = check_final(full, ids, origin, depth, where)
    new = check_final(focus, keep, origin, depth, where)
    need(new == {k: old[k] for k in keep}, where)
    a, b = full["summary"], focus["summary"]
    if a["leader"] == b["leader"]:
        need(
            [x for x in full["final"]["ranking"] if x["index"] in keep]
            == focus["final"]["ranking"],
            where,
        )
    return dict(
        realm=where[2],
        race=where[0],
        level=where[1],
        before=len(ids),
        retained=len(keep),
        pick=pick,
        refined=leader,
        full=a["leader"],
        focus=b["leader"],
        change=int(a["leader"] != b["leader"]),
        unresolved_before=int(a["unresolved"]),
        unresolved=int(b["unresolved"]),
        missing=int(a["leader"] not in keep),
        loss_pp=old[a["leader"]]["gain_pct"] - new[b["leader"]]["gain_pct"],
    )
