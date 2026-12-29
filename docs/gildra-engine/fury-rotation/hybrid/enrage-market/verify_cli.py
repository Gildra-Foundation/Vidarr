"""Reconcile both CLI formulations with the independent Rust sort and complete controls."""

import csv
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
OLD = BASE / "final-replay"
v = runpy.run_path(str(OLD / "check.py"))
c = v["c"]
need = c.require
places = ["1151", "eu", "us"]
files = ["actors/plate-11.json", "holdout/plate-eu.json", "holdout/plate-us.json"]
models = ["fixed", "enrage"]


def load(root, model):
    all_costs = {p: [] for p in places}
    rows = []
    for trial in range(3):
        path = root / f"{model}-{trial}"
        rates = c.table(path / "actors/time.csv") + c.table(path / "holdout/time.csv")
        for place, name, t in zip(places, files, rates, strict=True):
            raw = (path / name).read_bytes()
            need(
                t["mode"] == "plate"
                and sha256(raw).hexdigest() == t["digest"]
                and t.get("region", t.get("jobs"))
                == ("11" if place == "1151" else place),
                name,
            )
            ref = OLD / ("runs/extended-0/plate-11.json" if place == "1151" else name)
            if model == "fixed":
                need(raw == ref.read_bytes(), name)
            need(raw == (root / f"{model}-0" / name).read_bytes(), name)
            all_costs[place].append(t)
            batch = json.loads(raw)
            if place == "1151":
                meta = json.loads((path / "actors/resources.jsonl").read_bytes())
                actors = batch
                need([r["summary"] for r in actors] == meta["complete"]["jobs"], place)
            else:
                meta = batch
                actors = batch["actors"]
                for r, decision in zip(actors, meta["complete"]["jobs"], strict=True):
                    r["summary"] = decision
            need(meta["complete"]["complete_market"] is False, place)
            v["resources"](meta["resources"], actors)
            if trial == 0:
                rows.extend(actors)
    need(len(rows) == 20, model)
    return rows, all_costs


def compare(root):
    packed = {m: load(root, m) for m in models}
    _, refs = c.read_runs(BASE / "identity-replay/precision")
    for x in ("eu", "us"):
        refs.extend(
            json.loads(
                (BASE / f"precision-holdout/runs/control-{x}.json").read_bytes()
            )["actors"]
        )
    results = []
    for m in models:
        formula = "fixed" if m == "fixed" else "chain"
        raw = (BASE / f"enrage-priority/orders/{formula}.jsonl").read_bytes()
        scores = list(map(json.loads, raw.splitlines()))
        for old, row, ref, s in zip(
            packed["fixed"][0], packed[m][0], refs, scores, strict=True
        ):
            need(
                s["digest"] == row["audit"]["digest"]
                and s["profile"] == row["actor"]["profile_sha256"],
                "mismatched input",
            )
            top = [
                dict(
                    index=i,
                    priority=s["scores"][i],
                    price=s["carts"][i][0],
                    lots=s["carts"][i][1],
                )
                for i in s["order"][:5]
            ]
            # A different shortlist can change the reference, not the score
            # of a shared cart on the very same block of groups.
            shared = 0
            for stage in ("checked", "refined", "final"):
                if stage not in old or stage not in row:
                    continue
                a, b = old[stage], row[stage]
                if a["groups"] != b["groups"]:
                    continue
                need(a["seed"] == b["seed"], stage)

                def scores_by_id(batch):
                    return {
                        x["index"]: [x[k] for k in ("dps", "se", "gain_pct", "se_pp")]
                        for x in batch["ranking"]
                    }

                left, right = map(scores_by_id, (a, b))
                for i in left.keys() & right.keys():
                    need(left[i] == right[i], (stage, i))
                    shared += 1
            need(shared >= 1, "no shared equipped baseline")
            expected = {k: old[k] for k in ("actor", "audit", "summary")}
            expected["frozen"] = dict(old["frozen"], predictions=top)
            if m == "enrage":
                expected["frozen"]["priority_model"] = "enrage"
            result = v["evaluate"](row["audit"]["realm"], expected, row, ref)
            del result["unresolved_before"]
            trial = row[result["stage"]]["ranking"]
            bought = next(r for r in ref["control"]["ranking"] if r["index"])
            results.append(
                dict(
                    model=m,
                    shared=shared,
                    **result,
                    best_purchase=bought["index"],
                    purchase_hit=int(bought["index"] in s["order"][:5]),
                    first_purchase=next(r["index"] for r in trial if r["index"]),
                )
            )
    return results, packed


def summary(results, packed):
    for m in models:
        trial = [r for r in results if r["model"] == m]
        print(m, len(trial), "same-block scores", sum(r["shared"] for r in trial))
        for key in ["unresolved", "hit", "purchase_hit", "match"]:
            print(key, sum(r[key] for r in trial))
        print(
            "first purchase match",
            sum(r["best_purchase"] == r["first_purchase"] for r in trial),
        )
        print("final", sum(r["stage"] == "final" for r in trial))
        print(
            "mean and max abs pp",
            sum(r["mae_pp"] for r in trial) / len(trial),
            max(r["max_pp"] for r in trial),
        )
        print("max control loss pp", max(r["regret_pp"] for r in trial))
        print("place wall_median_s min_s max_s CPU_median_s peak_MiB")
        for name, cost in packed[m][1].items():
            print(name, *(f"{value:.4f}" for value in v["timing"](cost)))


if __name__ == "__main__":
    results, packed = compare(Path(sys.argv[1]))
    if len(sys.argv) > 2:
        summary(results, packed)
    else:
        writer = csv.DictWriter(sys.stdout, results[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(results)
