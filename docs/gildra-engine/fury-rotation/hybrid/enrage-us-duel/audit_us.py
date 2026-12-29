"""Audit one US finalist comparison, including the two earlier orders and prices."""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "enrage-duel"))
from verify import holdout, contrast, c

SOURCE = HERE.parent / "enrage-holdout/runs"
IDS = [0, 354, 355, 182, 187, 140]


def inputs():
    # The archived verifier reconciles every basket with the real capture.
    summary = list(holdout.verify(SOURCE))[-1]
    ctl = json.loads((SOURCE / "control-us.json").read_bytes())["actors"][1]
    fixed, chain = [
        json.loads((SOURCE / f"{name}.jsonl").read_text().splitlines()[3])
        for name in ("fixed", "chain")
    ]
    old = json.loads((HERE.parent / "enrage-scale/runs/enrage-us.json").read_bytes())[
        "actors"
    ][1]
    final = old["final"]
    one, two = final["ranking"][:2]
    pair = two["vs_leader"]
    c.require(
        all(ctl[k] == old[k] for k in ("actor", "audit"))
        and [p["index"] for p in old["frozen"]["predictions"]]
        == chain["order"][:5]
        == IDS[1:]
        and {v["index"] for v in ctl["control"]["ranking"] if v["contender"]}
        == {354, 355, 182}
        and summary["leader"] == 354
        and summary["runner"] == 355
        and (one["index"], two["index"]) == (355, 354)
        and final["groups"] == 8192
        and final["contrasts"]["unresolved"]
        and pair["index"] == 355
        and abs(pair["delta_dps"]) <= 3.3 * pair["se_dps"],
        "old runs",
    )
    print("full 354-355", summary["dps"] - ctl["control"]["ranking"][1]["dps"])
    print("CLI 354-355", pair["delta_dps"], "SE", pair["se_dps"])
    return ctl, fixed, chain, old


def verify(meta, trial, archive):
    ctl, fixed, chain, old = archive
    c.require(
        meta["seed"] == 66473367
        and meta["seed"]
        not in [
            ctl["control"]["seed"],
            *(old[s]["seed"] for s in ("checked", "refined", "final")),
        ]
        and meta["groups"] == 32768
        and meta["duration_us"] == 120_000_000
        and meta["profile"] == chain["profile"]
        and all(
            meta[k] == ctl["audit"][k]
            for k in ("realm", "snapshot", "digest", "budget")
        )
        and all(meta[k] == ctl["frozen"][k] for k in ("unique", "feasible")),
        "inputs",
    )
    for k in ("carts", "order"):
        c.require(
            sha256(json.dumps(chain[k], separators=(",", ":")).encode()).hexdigest()
            == meta[f"{k}_sha256"],
            k,
        )
    c.require([g["id"] for g in meta["gear"]] == IDS, "ids")
    for g in meta["gear"]:
        i = g["id"]
        c.require(
            [g["price"], g["lots"]] == chain["carts"][i]
            and g["priority"] == (chain["scores"][i] if i else None),
            i,
        )
    c.require(meta["gear"][0]["stats"] == ctl["actor"]["equipped_stats"][0], "equipped")
    subset = [[i, fixed["scores"][i]] for i in fixed["order"] if i in IDS[1:]]
    c.require(subset == meta["fixed_subset"], "pick")
    leader = contrast(trial, IDS, subset[0][0])
    c.require([v["id"] for v in trial["rows"][:2]] == [354, 355], "comparison")
    return leader


if __name__ == "__main__":
    archive = inputs()
    raw = (HERE / "results/rows.jsonl").read_bytes()
    (cost,) = c.table(HERE / "results/time.csv")
    c.require(
        cost["digest"] == sha256(raw).hexdigest() and cost["workers"] == "8", "digest"
    )
    data = list(map(json.loads, raw.splitlines()))
    leader = verify(*deepcopy(data), archive)
    print("winner", leader["id"], "gain", leader["vs_0_pp"], "SE pp", leader["se_pp"])
    print("unresolved", data[1]["unresolved"])
    for row in data[1]["rows"][1:]:
        gap = -row["delta_dps"]
        se = row["se_dps"]
        print(
            "354 minus",
            row["id"],
            gap,
            "SE",
            se,
            "bounds",
            gap - 3.3 * se,
            gap + 3.3 * se,
        )
    for name, change in [
        ("price", lambda m, t: m["gear"][1].update(price=0)),
        ("reuse", lambda m, t: m.update(seed=2912066018)),
        ("missing", lambda m, t: t["rows"].pop()),
        (
            "pair",
            lambda m, t: t["rows"][1].update(se_dps=t["rows"][1]["se_dps"] * 1.01),
        ),
        ("status", lambda m, t: t.update(unresolved=not t["unresolved"])),
    ]:
        meta, trial = deepcopy(data)
        change(meta, trial)
        try:
            verify(meta, trial, archive)
        except ValueError:
            print(name, "rejected")
        else:
            raise ValueError(f"{name} accepted")
    verify(*data, archive)
