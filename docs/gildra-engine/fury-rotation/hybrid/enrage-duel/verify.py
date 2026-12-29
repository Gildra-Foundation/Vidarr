"""Audit both blocks against the published orders, the auction and owned receipts."""

from hashlib import sha256
import json
from math import isclose, isfinite
import sys
from receipts import HERE, equip

sys.path.insert(0, str(HERE.parent / "enrage-holdout"))
import audit as holdout

c = holdout.source
RUNS = HERE.parent / "enrage-holdout/runs"
GROUPS = 32768
SEED = 66473299
WIDTH = 3.3
BLOCKS = {"results": [66, 103, 118, 2735, 34, 337], "extra": [0, 118, 68]}


def reference():
    first = next(holdout.verify(RUNS))
    control = json.loads((RUNS / "control-eu.json").read_bytes())["actors"][0]
    fixed, chain = [
        json.loads((RUNS / f"{name}.jsonl").read_text().splitlines()[0])
        for name in ("fixed", "chain")
    ]
    contenders = {r["index"] for r in control["control"]["ranking"] if r["contender"]}
    c.require(
        first["leader"] == 66
        and first["chain_rank"] == 6
        and first["fixed_rank"] == 7
        and chain["order"][:5] == BLOCKS["results"][1:]
        and contenders == set(BLOCKS["results"] + [68])
        and control["control"]["seed"] != SEED,
        "reference",
    )
    return control, fixed, chain


def owned(gear, actor, base):
    i = gear["id"]
    slots = {s["slot"]: s for s in actor["owned_variants"]}
    c.require(set(slots) == set(c.SLOTS) and len(actor["owned_variants"]) == 16, i)
    totals = list(
        map(sum, zip(*(v["plain"]["stats"] for v in slots.values()), strict=True))
    )
    totals.insert(2, 0)
    c.require([totals] == actor["equipped_stats"] == [gear["stats"]], i)
    c.require(actor["profile_sha256"] == sha256(equip(gear).encode()).hexdigest(), i)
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
    for old in base["owned_variants"]:
        if old["slot"] == "head" and i:
            c.require(
                slots["head"]["key"]
                == dict(snapshot=c.SNAPSHOT, realm=int(c.REALM), lot=gear["lots"][0]),
                i,
            )
        else:
            c.require(slots[old["slot"]] == old, i)


def contrast(trial, ids, pick):
    rows = trial["rows"]
    leader = rows[0]
    by_id = {v["id"]: v for v in rows}
    c.require(
        len(rows) == len(ids)
        and set(by_id) == set(ids)
        and all(
            0 < b["dps"] <= a["dps"] < float("inf") for a, b in zip(rows, rows[1:])
        ),
        "ranking",
    )
    for row in rows:
        row["vs_leader"] = {"se_dps": row["se_dps"]}
    for v in rows:
        i = v["id"]
        c.require(
            v["pick"] == pick
            and v["leader"] == leader["id"]
            and 0 < v["se"] < float("inf")
            and isclose(v["delta_dps"], v["dps"] - leader["dps"], abs_tol=1e-8)
            and max(0, abs(v["se"] - leader["se"]) - 1e-8)
            <= v["se_dps"]
            <= v["se"] + leader["se"] + 1e-8,
            i,
        )
        if v is leader:
            c.require(v["delta_dps"] == v["se_dps"] == 0, i)
        for ref, gain, error in [
            (by_id[ids[0]], f"vs_{ids[0]}_pp", "se_pp"),
            (by_id[pick], "vs_pick_pp", "pick_se_pp"),
        ]:
            c.require(
                isclose(v[gain], 100 * (v["dps"] / ref["dps"] - 1), abs_tol=1e-8)
                and v[error] >= 0
                and isfinite(v[error]),
                i,
            )
            c.check_error(v, ref, v[error], leader, i)
    unresolved = any(v["delta_dps"] + WIDTH * v["se_dps"] >= 0 for v in rows[1:])
    c.require(unresolved is trial["unresolved"], "threshold")
    return leader


def validate(name, data, reference, proof):
    control, fixed, chain = reference
    meta, trial = data
    ids = BLOCKS[name]
    c.require(
        meta["groups"] == GROUPS
        and meta["seed"] == SEED
        and meta["duration_us"] == 120_000_000,
        "groups",
    )
    for k in ("snapshot", "realm", "budget", "digest"):
        c.require(meta[k] == control["audit"][k], k)
    for k in ("feasible", "unique"):
        c.require(meta[k] == control["frozen"][k], k)
    c.require(meta["profile"] == chain["profile"], "profile")
    for k in ("order", "carts"):
        raw = json.dumps(chain[k], separators=(",", ":")).encode()
        c.require(meta[f"{k}_sha256"] == sha256(raw).hexdigest(), k)
    c.require([g["id"] for g in meta["gear"]] == ids, "ids")
    for g in meta["gear"]:
        i = g["id"]
        c.require([g["price"], g["lots"]] == chain["carts"][i] and g["lots"][1] == 0, i)
        c.require(g["priority"] == (chain["scores"][i] if i else None), i)
        owned(g, proof[i], control["actor"])
    subset = [[i, fixed["scores"][i]] for i in fixed["order"] if i in ids[1:]]
    c.require(subset == meta["fixed_subset"], "fixed subset")
    return contrast(trial, ids, subset[0][0])


def read(name):
    folder = HERE / name
    raw = (folder / "rows.jsonl").read_bytes()
    (cost,) = c.table(folder / "time.csv")
    c.require(
        cost["digest"] == sha256(raw).hexdigest() and cost["workers"] == "8", "digest"
    )
    return [json.loads(v) for v in raw.splitlines()]


def receipts():
    rows = [
        json.loads(line) for line in (HERE / "equipped.jsonl").read_text().splitlines()
    ]
    c.require([r["id"] for r in rows] == BLOCKS["results"] + [68], "receipts")
    return {
        0: json.loads((RUNS / "control-eu.json").read_bytes())["actors"][0]["actor"],
        **{r["id"]: r["actor"] for r in rows},
    }


def check():
    ref = reference()
    proof = receipts()
    anchor = None
    for name in BLOCKS:
        data = read(name)
        lead = validate(name, data, ref, proof)
        shared = lead["id"], lead["dps"], lead["se"]
        c.require(lead["id"] == 118 and (anchor is None or anchor == shared), "match")
        anchor = shared
        print(name, "leader", shared, "unresolved", data[1]["unresolved"])
        for r in data[1]["rows"][1:]:
            delta = -r["delta_dps"]
            se = r["se_dps"]
            print(
                r["id"],
                "gap",
                delta,
                "SE",
                se,
                "lower",
                delta - WIDTH * se,
                "upper",
                delta + WIDTH * se,
            )
    for name, method in zip(("fixed", "chain"), ref[1:], strict=True):
        rank = 1 + method["order"].index(anchor[0])
        print(name, "rank", rank, "hit", rank <= 5)


if __name__ == "__main__":
    check()
