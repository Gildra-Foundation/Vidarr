"""Independent checks for the three possible looks, prices, inputs and final rankings."""

import csv
from hashlib import sha256
import json
from math import isclose, sqrt
from pathlib import Path
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
sys.path.insert(0, str(BASE / "identity-replay"))
import compare as c
from stats import timing

need = c.require
N = 512
F = 8192
WIDTH = 3.3


def read(folder, i):
    (time,) = c.table(folder / "time.csv")
    raw = (folder / "plate-11.json").read_bytes()
    meta = json.loads((folder / "resources.jsonl").read_text())
    rows = json.loads(raw)
    need(
        time["mode"] == "plate"
        and time["jobs"] == "11"
        and time["resident"] == "3"
        and time["digest"] == sha256(raw).hexdigest(),
        folder,
    )
    need(
        meta["complete"]["jobs"] == [x["summary"] for x in rows] and len(rows) == 16,
        folder,
    )
    need(all(x["frozen"]["seed"] == 12039141 + i for x in rows), folder)
    return rows, meta["resources"], time


def stage_rule(values, stage):
    everyone = values["ranking"]
    direct = values["contrasts"]
    leader = everyone[0]
    need(direct["width_se"] == WIDTH and direct["pair_count"] == 15, stage)
    for index, row in enumerate(everyone):
        gap = row["vs_leader"]
        se = gap["se_dps"]
        need(
            gap["index"] == leader["index"]
            and isclose(gap["delta_dps"], row["dps"] - leader["dps"], abs_tol=1e-8),
            stage,
        )
        need(
            abs(leader["se"] - row["se"]) - 1e-8
            <= se
            <= leader["se"] + row["se"] + 1e-8
            and se >= 0,
            stage,
        )
        if index == 0:
            need(se == gap["delta_dps"] == 0, stage)

    def separated(w):
        return all(
            -v["vs_leader"]["delta_dps"] > w * v["vs_leader"]["se_dps"]
            for v in everyone[1:]
        )

    close = not separated(WIDTH)
    need(close is direct["unresolved"], stage)
    if stage == "final":
        need("next_groups" not in direct, stage)
        return None
    depth = None
    if close:
        depth = (
            F
            if stage == "refined"
            else (2 * N if separated(WIDTH / sqrt(2)) else 4 * N)
        )
    need(direct["next_groups"] == depth, stage)
    return depth


def evaluate(label, old, new, control):
    frozen = new["frozen"]
    need(
        frozen
        == dict(
            old["frozen"], direct_width_se=WIDTH, final_groups=F, final_offset=5 * N
        ),
        label,
    )
    need(frozen["groups"] == N and frozen["seed"] != control["frozen"]["seed"], label)
    for key in ["actor", "audit"]:
        need(new[key] == old[key] == control[key], label)
    full = control["control"]["ranking"]
    all_scores = {x["index"]: x for x in full}
    need(
        len(full) == len(all_scores) == frozen["unique"]
        and set(all_scores) == set(range(len(full))),
        label,
    )
    chosen = frozen["predictions"]
    ids = {v["index"] for v in chosen} | {0}
    need(len(chosen) == 5 and len(ids) == 6, label)
    n = N
    stages = []
    for stage, offset in [("checked", 0), ("refined", N), ("final", 5 * N)]:
        if n is None:
            need(stage not in new, label)
            continue
        stages.append(stage)
        result = new[stage]
        expected = (frozen["seed"] + offset * (0x9E3779B97F4A7C15 << 32)) % (1 << 64)
        need(result["groups"] == n and result["seed"] == expected, label)
        ranking = result["ranking"]
        index = {v["index"]: v for v in ranking}
        need(
            len(ranking) == 6
            and set(index) == ids
            and all(a["dps"] >= b["dps"] for a, b in zip(ranking, ranking[1:])),
            label,
        )
        if stage in old and old[stage]["groups"] == n:
            need(ranking == old[stage]["ranking"], label)
        pick = index[chosen[0]["index"]]
        for x in ranking:
            ref = all_scores[x["index"]]
            need(x["lots"] == ref["lots"] and x["price"] == ref["price"], label)
            need(
                0 < x["dps"] < float("inf")
                and isclose(
                    x["gain_pct"], 100 * (x["dps"] / index[0]["dps"] - 1), abs_tol=1e-8
                ),
                label,
            )
            pair = x["vs_pick"]
            need(
                pair["index"] == pick["index"]
                and isclose(
                    pair["gap_pct"], 100 * (x["dps"] / pick["dps"] - 1), abs_tol=1e-8
                ),
                label,
            )
            c.check_error(x, index[0], x["se_pp"], ranking[0], label)
            c.check_error(x, pick, pair["se_pp"], ranking[0], label)
        n = stage_rule(result, stage)
    lead = ranking[0]
    summary = new["summary"]
    need(
        summary
        == dict(
            stage=stages[-1],
            unresolved=result["contrasts"]["unresolved"],
            leader=lead["index"],
            no_purchase=lead["index"] == 0,
        ),
        label,
    )
    errors = [
        abs(v["gain_pct"] - all_scores[v["index"]]["gain_pct"])
        for v in ranking
        if v["index"]
    ]
    return dict(
        case=label,
        profile=new["actor"]["race"],
        level=new["actor"]["level"],
        seed=frozen["seed"],
        stage=stages[-1],
        used=sum(new[x]["groups"] for x in stages),
        unresolved_before=int(old["summary"]["unresolved"]),
        unresolved=int(summary["unresolved"]),
        leader=lead["index"],
        control=full[0]["index"],
        hit=int(full[0]["index"] in ids),
        match=int(lead["index"] == full[0]["index"]),
        gain_pp=lead["gain_pct"],
        se_pp=lead["se_pp"],
        mae_pp=sum(errors) / len(errors),
        max_pp=max(errors),
        regret_pp=full[0]["gain_pct"] - all_scores[lead["index"]]["gain_pct"],
    )


def resources(meta, rows):
    slots = [i for i, v in enumerate(rows) if "final" in v]
    expected = [i for i, grant in enumerate(meta["final_workers"]) if grant]
    need(slots == expected and len(meta["final_workers"]) == len(rows), "sparse final")
    need(
        meta["profiles"] == len(rows)
        and meta["limit_bytes"] == 192 << 20
        and meta["preparations"] == 1,
        "memory",
    )
    need(len(meta["final_batches"]) == len(slots), "final batches")
    for i, b in zip(slots, meta["final_batches"]):
        need(
            b["jobs"] == [i]
            and b["workers"] == meta["final_workers"][i]
            and b["before"] == b["candidates"] == 6
            and b["vector_groups"] == 6 * F,
            i,
        )
        need(meta["shared_bytes"] + b["reserved_bytes"] <= meta["limit_bytes"], i)


def holdout(folder):
    root = BASE / "precision-holdout/runs"
    out = []
    for name, cost in zip(["eu", "us"], c.table(folder / "time.csv"), strict=True):

        def read_row(path, mode):
            blob = (path / f"{mode}-{name}.json").read_bytes()
            if path == folder:
                need(
                    cost["region"] == name
                    and cost["digest"] == sha256(blob).hexdigest(),
                    name,
                )
            report = json.loads(blob)
            rows = report["actors"]
            for row, summary in zip(rows, report["complete"]["jobs"], strict=True):
                row["summary"] = summary
            if path == folder:
                resources(report["resources"], rows)
            return rows

        for a, b, t in zip(
            read_row(root, "plate"),
            read_row(folder, "plate"),
            read_row(root, "control"),
            strict=True,
        ):
            out.append(evaluate(name, a, b, t))
    need(len(out) == 4, "holdout")
    return out


def replay(folder):
    _, control = c.read_runs(BASE / "identity-replay/precision")
    rows = []
    costs = {"default": [], "extended": []}
    for i in range(3):
        old, res, t = read(folder / f"default-{i}", i)
        path = BASE / f"identity-depth/runs/all-{i}/plate-11.json"
        need(
            path.read_bytes() == (folder / f"default-{i}/plate-11.json").read_bytes()
            and "final_batches" not in res,
            i,
        )
        costs["default"].append(t)
        new, meta, t = read(folder / f"extended-{i}", i)
        costs["extended"].append(t)
        resources(meta, new)
        rows.extend(
            evaluate("1151", a, b, x) for a, b, x in zip(old, new, control, strict=True)
        )
    return rows, costs


def summary(rows, label):
    print(label, len(rows))
    for k in ["unresolved_before", "unresolved", "hit", "match"]:
        print(k, sum(x[k] for x in rows))
    print("final", sum(x["stage"] == "final" for x in rows))
    print(
        "mean and max abs pp",
        sum(x["mae_pp"] for x in rows) / len(rows),
        max(x["max_pp"] for x in rows),
    )
    print("max control regret pp", max(x["regret_pp"] for x in rows))


if __name__ == "__main__":
    extra = holdout(HERE / "holdout")
    previous, times = replay(HERE / "runs")
    if len(sys.argv) > 1:
        summary(extra, "holdout")
        summary(previous, "1151")
        print("mode wall_median_s min_s max_s CPU_median_s peak_MiB")
        for mode, group in times.items():
            print(mode, *(f"{v:.4f}" for v in timing(group)))
        print(
            "holdout 2 regions, 1 process each",
            *(f"{v:.4f}" for v in timing(c.table(HERE / "holdout/time.csv"))),
        )
    else:
        writer = csv.DictWriter(sys.stdout, extra[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(extra + previous)
