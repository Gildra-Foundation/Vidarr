"""Confirm frozen references and direct pairs without mixing sample ranges."""

from pathlib import Path
import sys
import json
from repeat import HERE, BASE, JOBS, ORIGINAL, GROUPS, SEED, following

sys.path.insert(0, str(BASE))
import validate as v
from validate import require, original


def check(run):
    meta = run["complete"]
    info = run["resources"]
    require(JOBS == [3, 9, 15, 27, 39] and not meta["complete_market"], "jobs")
    require(info["profiles"] == 1 and info["limit_bytes"] == 160 * 2**20, "budget")
    trace = original.inventory("party-intake/rows.csv")
    caps = original.inventory("party-prepared/markets.csv")
    bounds = original.inventory("equipped-budget/bounds.csv")
    for key in caps:
        caps[key]["unique"] = bounds[key]["changed"]
    seeds = {"plate": SEED, "control": v.SEEDS["control"]}
    print("seed", SEED, "groups", GROUPS, "after", following(SEED, GROUPS))
    for k, row, summary in zip(JOBS, run["rows"], meta["jobs"], strict=True):
        prior = ORIGINAL[k]
        row = {**row, "summary": summary}
        require(
            SEED == following(prior["refined"]["seed"], prior["refined"]["groups"]),
            "range",
        )
        require(
            row["audit"] == prior["audit"] and row["actor"] == prior["actor"], "origin"
        )
        require(
            row["frozen"] == dict(prior["frozen"], seed=SEED, groups=GROUPS),
            "shortlist",
        )
        ranking = original.verify_row(
            row,
            k // 3,
            0,
            "plate",
            trace,
            caps,
            profiles=v.PROFILES,
            seeds=seeds,
            groups=GROUPS,
        )
        old = prior["refined"]["ranking"][0]
        print(k, prior["audit"]["realm"], "previous", old["index"])
        for stage in ("checked", "refined"):
            if stage not in row:
                continue
            top, other, *_ = row[stage]["ranking"]
            print(
                stage,
                top["index"],
                top["lots"],
                top["price"],
                "gain_pct",
                round(top["gain_pct"], 6),
                "second",
                other["index"],
                other["price"],
                "dps_delta",
                round(top["dps"] - other["dps"], 6),
                "gap_pp",
                round(top["gain_pct"] - other["gain_pct"], 6),
                "se_gain_pp",
                round(top["se_pp"], 6),
            )
        print(
            "unresolved",
            int(summary["unresolved"]),
            "same",
            int(ranking[0]["index"] == old["index"]),
        )
    for stage in ["verification_batches", "refinement_batches"]:
        require(len(info[stage]) == 1, "one actor")
        for part in info[stage]:
            require(
                part["jobs"] == list(range(5))
                and part["before"] == 30
                and part["candidates"] == 14
                and part["workers"] == 8,
                "membership",
            )
            print(
                stage, *[part[k] for k in ("jobs", "before", "candidates", "workers")]
            )
    t = run["timing"]
    print(
        f"wall {float(t['wall_s']):.3f} CPU {float(t['user_s'])+float(t['sys_s']):.3f} RSS_MiB {t['max_rss_kib']/1024:.3f}"
    )


if __name__ == "__main__":
    check(json.loads(Path(sys.argv[1]).read_bytes()))
