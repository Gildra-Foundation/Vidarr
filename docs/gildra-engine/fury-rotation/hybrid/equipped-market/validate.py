"""Verify alternate fixtures, their frozen rankings and all exhaustive outsiders."""

import json
from pathlib import Path
import sys
from series import CONTROLS, HERE, PROFILES, SEEDS, schedule, reference

sys.path.insert(0, str(HERE.parent / "party-market"))
import check as original
from check import require

DIGEST = "b9f1859542edeb2dbebd74f050225a3a86f3efa83512dc2fd5754b3f887b9075"
STATS = [
    [259, 362, 0, 283, 174, 265, 43],
    [1061, 1370, 27, 475, 915, 948, 68],
    [1658, 1857, 27, 835, 935, 987, 274],
]
EXPECTED = {
    "head": (1859362742, 159161, [6654, 1712], 81, 3595, 74, [17, 42, 0, 0, 21, 12]),
    "chest": (1860918173, 106687, [6654, 125], 51, 434, 46, [9, 32, 0, 10, 8, 0]),
}


def owned(actor, index):
    require(actor["consumes_market_stock"] is False, "owned stock")
    require(actor["equipped_stats"] == [STATS[index]], "equipped stats")
    sources = actor["owned_variants"]
    require(
        len(sources) == 2 and {v["slot"] for v in sources} == EXPECTED.keys(), "slots"
    )
    for v in sources:
        name = v["slot"]
        lot, item, bonuses, drop, tuning, level, stats = EXPECTED[name]
        require(v["region"] == "us" and v["digest"] == DIGEST, "receipt")
        require(v["key"] == dict(snapshot="us-20261225", realm=1151, lot=lot), "lot")
        physical = v["item"]
        require(
            (physical["id"], physical["context"], physical["bonus_lists"])
            == (item, 0, bonuses),
            "identity",
        )
        require(
            physical["modifiers"]
            == [dict(type=9, value=drop), dict(type=28, value=tuning)],
            "modifiers",
        )
        require(
            v["plain"] == dict(level=level, stats=stats, weapon=None), "contribution"
        )


def check(root, out):
    require(SEEDS["control"] != SEEDS["plate"], "seeds")
    for pinned, actual in zip(reference.PROFILES, PROFILES, strict=True):
        expected = []
        for line in pinned.read_text().splitlines():
            slot = line.partition("=")[0]
            if slot in EXPECTED:
                line = f"{slot}=variant/us-20261225/1151/{EXPECTED[slot][0]}"
            expected.append(line)
        require(expected == actual.read_text().splitlines(), actual.name)
    caps = original.inventory("party-prepared/markets.csv")
    bounds = original.inventory("equipped-budget/bounds.csv")
    for key, v in caps.items():
        b = bounds[key]
        require(v["unique"] == b["pinned"] and v["offers"] == b["offers"], key)
        v["unique"] = b["changed"]
    original.check(
        root,
        out,
        profiles=PROFILES,
        series=schedule,
        seeds=SEEDS,
        controls=CONTROLS,
        caps=caps,
    )
    rows = json.loads(
        (root / ("plate-" + "+".join(map(str, range(14))) + ".json")).read_text()
    )
    for i, r in enumerate(rows):
        owned(r["actor"], i % 3)
        if r["summary"]["unresolved"]:
            top = r["refined"]["ranking"]
            print(
                "uncertain",
                i,
                r["audit"]["realm"],
                top[0]["index"],
                top[1]["index"],
                f"gap_pp {top[0]['gain_pct']-top[1]['gain_pct']:.6f}",
            )
    print(
        "changed_sums",
        sum(r["frozen"]["unique"] for r in rows),
        "feasible",
        sum(r["frozen"]["feasible"] for r in rows),
    )
    for j in CONTROLS:
        for i, r in enumerate(json.loads((root / f"control-{j}.json").read_text())):
            owned(r["actor"], i)
            a = rows[j * 3 + i]
            require(
                not (a["summary"]["unresolved"] and a["summary"]["stage"] != "refined"),
                "incomplete confirmation",
            )
            print(
                "control",
                j,
                original.NAMES[i],
                "stage",
                a["summary"]["stage"],
                "groups",
                a[a["summary"]["stage"]]["groups"],
                "full_groups",
                r["control"]["groups"],
                "uncertain",
                int(a["summary"]["unresolved"]),
            )


if __name__ == "__main__":
    check(Path(sys.argv[1]), Path(sys.argv[2]))
