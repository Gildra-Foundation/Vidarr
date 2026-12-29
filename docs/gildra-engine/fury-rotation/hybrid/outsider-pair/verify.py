"""Audit preselected baskets, price and ownership receipts, and the paired SE."""

import csv
from hashlib import sha256
import json
from math import isclose, isfinite
import sys
from receipts import equip, HERE

sys.path.insert(0, str(HERE.parent / "identity-replay"))
import compare as c

RUNS = HERE.parent / "precision-holdout/runs"
IDS = [93, 106, 104, 91, 105, 92]


def read_market():
    c.SNAPSHOT = "eu-20261224"
    c.REALM = "1925"
    digest, lots, classes = c.market()
    original = json.loads((RUNS / "plate-eu.json").read_bytes())["actors"][0]
    control = json.loads((RUNS / "control-eu.json").read_bytes())["actors"][0]
    c.require(
        original["audit"]["digest"] == control["audit"]["digest"] == digest, "capture"
    )
    order = control["control"]["ranking"]
    c.require(
        order[0]["index"] == 93 and original["refined"]["ranking"][0]["index"] == 106,
        "reference",
    )
    c.require(
        set(IDS) == {93, *(p["index"] for p in original["frozen"]["predictions"])},
        "shortlist",
    )
    index = {v["index"]: v for v in order}
    for i in IDS:
        c.check_cart(index[i], lots, classes, i)
    return original, index


def receipts(case, actor, base):
    i = case["id"]
    c.require(actor["equipped_stats"] == [case["stats"]], i)
    c.require(actor["profile_sha256"] == sha256(equip(case).encode()).hexdigest(), i)
    slots = {r["slot"]: r for r in actor["owned_variants"]}
    c.require(set(slots) == set(c.SLOTS) and len(actor["owned_variants"]) == 16, i)
    total = list(
        map(sum, zip(*(v["plain"]["stats"] for v in slots.values()), strict=True))
    )
    total.insert(2, 0)
    c.require(total == case["stats"], i)
    for k in (
        "weapon_dps",
        "weapons",
        "race",
        "branch",
        "level",
        "full_plate",
        "gear_effects",
        "excluded_omnium",
    ):
        c.require(actor[k] == base[k], i)
    for k, n in zip(("head", "chest"), case["lots"], strict=True):
        c.require(
            slots[k]["key"] == dict(snapshot=c.SNAPSHOT, realm=int(c.REALM), lot=n), i
        )
    for old in base["owned_variants"]:
        if old["slot"] not in ("head", "chest"):
            c.require(slots[old["slot"]] == old, i)


def contrast(rows, width, pick):
    leader = rows[0]
    by_id = {v["id"]: v for v in rows}
    left = by_id[93]
    for row in rows:
        row["vs_leader"] = {"se_dps": row["se_dps"]}
    c.require(
        len(rows) == len(by_id)
        and all(
            0 < b["dps"] <= a["dps"] < float("inf") for a, b in zip(rows, rows[1:])
        ),
        "rank",
    )
    for row in rows:
        k = row["id"]
        c.require(
            row["leader"] == leader["id"] and row["pick"] == pick and row["se"] > 0, k
        )
        c.require(
            isclose(row["delta_dps"], row["dps"] - leader["dps"], abs_tol=1e-8), k
        )
        c.require(
            abs(row["se"] - leader["se"]) - 1e-8
            <= row["se_dps"]
            <= row["se"] + leader["se"] + 1e-8,
            k,
        )
        if row is leader:
            c.require(row["se_dps"] == row["delta_dps"] == 0, k)
        for base, gain, error in [
            (left, "vs_93_pp", "se_pp"),
            (by_id[pick], "vs_pick_pp", "pick_se_pp"),
        ]:
            c.require(
                isclose(row[gain], 100 * (row["dps"] / base["dps"] - 1), abs_tol=1e-8),
                k,
            )
            c.check_error(row, base, row[error], leader, k)
    return any(v["delta_dps"] + width * v["se_dps"] >= 0 for v in rows[1:])


def validate():
    base, index = read_market()
    equipped = [
        json.loads(line) for line in (HERE / "equipped.jsonl").read_text().splitlines()
    ]
    c.require([v["id"] for v in equipped] == IDS, "ids")
    proof = {v["id"]: v["actor"] for v in equipped}
    first = None
    for name, n, seed, width, ids in [
        ("results", 65536, 41691721, 3.2, IDS),
        ("duel", 262144, 19351703, 3.3, IDS[:2]),
    ]:
        root = HERE / name
        raw = (root / "rows.jsonl").read_bytes()
        forecast, comparison = [json.loads(s) for s in raw.splitlines()]
        (t,) = c.table(root / "time.csv")
        c.require(t["workers"] == "8" and t["digest"] == sha256(raw).hexdigest(), name)
        c.require(
            forecast["groups"] == n
            and forecast["seed"] == seed
            and forecast["duration_us"] == 120_000_000,
            name,
        )
        for k in ("digest", "snapshot", "realm", "budget"):
            c.require(forecast[k] == base["audit"][k], k)
        for k in ("feasible", "unique"):
            c.require(forecast[k] == base["frozen"][k], k)
        c.require([r["id"] for r in forecast["gear"]] == ids, name)
        for record in forecast["gear"]:
            i = record["id"]
            c.require(all(record[k] == index[i][k] for k in ("price", "lots")), i)
            receipts(record, proof[i], base["actor"])
        priorities = forecast["priorities"]
        c.require(
            len(priorities) == 127
            and set(k for k, _ in priorities) == set(range(1, 128)),
            name,
        )
        c.require(
            priorities == sorted(priorities, key=lambda p: (-p[1], p[0]))
            and all(isfinite(x) for _, x in priorities),
            name,
        )
        c.require(
            priorities[:5]
            == [[x["index"], x["priority"]] for x in base["frozen"]["predictions"]],
            name,
        )
        if first is None:
            first = forecast
        c.require(
            priorities == first["priorities"]
            and forecast["gear"] == first["gear"][: len(ids)],
            name,
        )
        expected = [r for r in priorities if r[0] in ids[1:]]
        c.require(forecast["predictions"] == expected, name)
        rows = comparison["rows"]
        c.require({v["id"] for v in rows} == set(ids), name)
        c.require(
            comparison["unresolved"] is contrast(rows, width, expected[0][0]), name
        )
        a, b = [next(x for x in rows if x["id"] == i) for i in IDS[:2]]
        c.require(rows[0] in (a, b), name)
        gap = b["dps"] - a["dps"]
        se = rows[1]["se_dps"]
        print(
            name,
            "groups",
            n,
            "leader",
            rows[0]["id"],
            "unresolved",
            comparison["unresolved"],
        )
        print(
            "DPS 106-93",
            gap,
            "SE",
            se,
            "z",
            gap / se,
            "band",
            gap - width * se,
            gap + width * se,
        )
        print(
            "gain % relative to 93",
            b["vs_93_pp"],
            "SE pp",
            b["se_pp"],
            "band",
            b["vs_93_pp"] - width * b["se_pp"],
            b["vs_93_pp"] + width * b["se_pp"],
        )
        print(
            "wall CPU RSS MiB",
            t["wall_s"],
            float(t["user_s"]) + float(t["sys_s"]),
            int(t["rss_kib"]) / 1024,
        )
    print("first six formula scores", first["priorities"][:6])
    print("price difference copper", index[106]["price"] - index[93]["price"])


if __name__ == "__main__":
    validate()
