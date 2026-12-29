"""Reconstruct every change of decision from the retained matched groups."""

from pathlib import Path
import sys
import json
from hashlib import sha256
from math import erf, sqrt
import csv

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "market-retry"
sys.path.insert(0, str(BASE))
from replay import cases
import validate as v
from validate import original as check, require


def compare(r, prior):
    require(
        all(r[k] == prior[k] for k in ["actor", "audit", "frozen"]), "starting state"
    )
    for step in ("checked", "refined"):
        if step not in r:
            continue
        row = r[step]
        require("contrasts" in row, step)
        if step not in prior:
            continue
        require(
            row["seed"] == prior[step]["seed"]
            and row["groups"] == prior[step]["groups"],
            "sample",
        )
        require(
            [{k: x for k, x in t.items() if k != "vs_leader"} for t in row["ranking"]]
            == prior[step]["ranking"],
            "score or order changed",
        )


def audit(path):
    # This union bound covers fifteen pairs at two looks under normality
    # only. Dependence between the two decisions need not be estimated.
    print("approx_normal_union", round(30 * (1 - erf(3.2 / sqrt(2))), 6))
    trace = check.inventory("party-intake/rows.csv")
    for name, case, _ in cases():
        caps = check.inventory("party-prepared/markets.csv")
        if name == "equipped":
            bounds = check.inventory("equipped-budget/bounds.csv")
            for k in caps:
                caps[k]["unique"] = bounds[k]["changed"]
        source = BASE / "runs" / name
        old = json.loads(next(source.glob("plate-0+*.json")).read_bytes())
        raw = next((path / name).glob("plate-0+*.json")).read_bytes()
        (timing,) = check.table(path / name / "time.csv")
        require(sha256(raw).hexdigest() == timing["digest"], "digest")
        data = json.loads(raw)
        output = json.loads((path / name / "resources.jsonl").read_bytes())
        require(
            len(data) == 42
            and [r["summary"] for r in data] == output["complete"]["jobs"],
            "rows",
        )
        require(not output["complete"]["complete_market"], "scope")
        for i, (r, p) in enumerate(zip(data, old, strict=True)):
            compare(r, p)
            check.verify_row(
                r,
                i // 3,
                i % 3,
                "plate",
                trace,
                caps,
                profiles=case.PROFILES,
                seeds=case.SEEDS,
            )
            if r["summary"] != p["summary"] or r["summary"]["unresolved"]:
                t = r[r["summary"]["stage"]]["ranking"]
                g = t[1]["vs_leader"]
                print(
                    i,
                    r["audit"]["realm"],
                    check.NAMES[i % 3],
                    "before",
                    p["summary"]["stage"],
                    int(p["summary"]["unresolved"]),
                    "now",
                    r["summary"]["stage"],
                    int(r["summary"]["unresolved"]),
                    "leader",
                    p["summary"]["leader"],
                    r["summary"]["leader"],
                    "gap",
                    round(-g["delta_dps"], 6),
                    "se",
                    round(g["se_dps"], 6),
                )
        for label, rows in [("before", old), ("now", data)]:
            print(
                name,
                label,
                "refined",
                sum("refined" in r for r in rows),
                "unresolved",
                sum(r["summary"]["unresolved"] for r in rows),
            )
        print(
            "same_winners",
            sum(
                p["summary"]["leader"] == r["summary"]["leader"]
                for r, p in zip(data, old)
            ),
        )
        control = json.loads(
            next(
                (BASE / "runs" / (name + "-control")).glob("control-*.json")
            ).read_bytes()
        )
        j = case.CONTROLS[0]
        errors = []
        winners = 0
        for k, r in enumerate(control):
            chosen = data[3 * j + k]
            ranking = r["control"]["ranking"]
            require(
                r["frozen"] == dict(chosen["frozen"], seed=case.SEEDS["control"]),
                "full control",
            )
            winners += int(chosen["summary"]["leader"] == ranking[0]["index"])
            lookup = {t["index"]: t for t in ranking}
            for t in chosen[chosen["summary"]["stage"]]["ranking"]:
                q = lookup[t["index"]]
                require(q["lots"] == t["lots"] and q["price"] == t["price"], "cart")
                if t["index"]:
                    errors.append(abs(q["gain_pct"] - t["gain_pct"]))
        print(
            "controls",
            winners,
            "of 3",
            "purchases",
            len(errors),
            "mae_pp",
            round(sum(errors) / len(errors), 6),
        )
        print(
            f"wall {float(timing['wall_s']):.3f} CPU {float(timing['user_s'])+float(timing['sys_s']):.3f} peak_MiB {int(timing['rss_kib'])/1024:.3f}"
        )


if __name__ == "__main__":
    audit(Path(sys.argv[1]))
