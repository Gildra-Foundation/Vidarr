"""Reconcile committed budgets, nested lengths and independent confirmations."""

import csv
from hashlib import sha256
import json
from math import hypot
from pathlib import Path
from statistics import mean
import sys

from collect import CASE, HERE, SEED, N, selected
from verify import check, require, result

KEY = "+".join(map(str, range(14)))


def vectors(name):
    with (HERE.parent / "plate-partition/keys.tsv").open() as stream:
        return {
            (int(t["job"]), int(t["index"])): (
                (int(t["head"]), int(t["chest"])),
                tuple(
                    int(t[f])
                    for f in "strength armor bonus crit haste mastery vers".split()
                ),
            )
            for t in csv.DictReader(stream, delimiter="\t")
            if t["case"] == name
        }


def budgets(rows, fixed=False):
    for row in rows:
        contrasts = row["checked"]["contrasts"]
        require(("next_groups" in contrasts) != fixed, "confirmation schema")
        if not fixed:
            target = row.get("refined", {}).get("groups")
            require(contrasts["next_groups"] == target, "predeclared count")


def work(folder, rows, name, fixed=False):
    budgets(rows, fixed)
    keys = vectors(name)
    require(len(keys) == 252, "keys")
    resources = json.loads((folder / "resources.jsonl").read_bytes())["resources"]
    for phase, field in [
        ("checked", "verification_batches"),
        ("refined", "refinement_batches"),
    ]:
        seen = []
        work = []
        for batch in resources[field]:
            count = {}
            ids = batch["jobs"]
            seen.extend(ids)
            require(len({i % 3 for i in ids}) == 1, "actor")
            for i in ids:
                record = rows[i][phase]
                for item in record["ranking"]:
                    lots, key = keys[i, item["index"]]
                    require(list(lots) == item["lots"], "lot identity")
                    count[key] = max(count.get(key, 0), record["groups"])
            required = sum(count.values())
            require(1 <= len(count) == batch["candidates"] <= 33, "variants")
            require(batch["before"] == 6 * len(ids), "shortlist")
            if not fixed:
                require(batch["vector_groups"] == required, "work")
            work.append(required)
        require(
            sorted(seen) == [i for i, t in enumerate(rows) if phase in t], "dispatch"
        )
        print(folder.name, phase, work, sum(work))


def observe(old, new):
    short = []
    for i, (a, b) in enumerate(zip(old, new, strict=True)):
        for f in ("actor", "audit", "frozen"):
            require(a[f] == b[f], f)
        extra = b["checked"]["contrasts"]["next_groups"]
        expected = dict(a["checked"]["contrasts"], next_groups=extra)
        require(b["checked"] == dict(a["checked"], contrasts=expected), "same pilot")
        if extra is None:
            require("refined" not in a and "refined" not in b, "no extra")
            require(a["summary"] == b["summary"], "same pilot decision")
        else:
            require(a["refined"]["groups"] == 16384, "fixed budget")
            require(b["refined"]["groups"] == extra, "saved budget")
            require(a["refined"]["seed"] == b["refined"]["seed"], "same fresh stream")
            if extra == 16384:
                require(a["refined"] == b["refined"], "same long estimate")
                require(a["summary"] == b["summary"], "same long decision")
            else:
                require(extra == 8192, "short budget")
                short.append(i)
    require(short == sorted(sum(selected(), [])), "predeclared subset")
    print("short", short)
    print(
        "fixed vs adaptive",
        sum(a["summary"]["leader"] == b["summary"]["leader"] for a, b in zip(old, new)),
        "of",
        len(new),
    )
    print(
        "unresolved",
        *[
            [i for i, t in enumerate(rows) if t["summary"]["unresolved"]]
            for rows in (old, new)
        ],
    )


def holdout(root, actor, indices):
    name = "+".join(str(i // 3) for i in indices)
    folder = root / str(actor)
    raw = (folder / f"plate-{name}.json").read_bytes()
    with (folder / "time.csv").open() as stream:
        (t,) = csv.DictReader(stream)
    require(sha256(raw).hexdigest() == t["digest"] and t["jobs"] == name, "holdout")
    meta = json.loads((folder / "resources.jsonl").read_bytes())
    rows = json.loads(raw)
    require(
        meta["complete"]["jobs"] == [x["summary"] for x in rows], "holdout summaries"
    )
    require(meta["resources"]["profiles"] == 1, "single profile")
    budgets(rows)
    return rows


def independent(root, fixed, new, out):
    trace = check.inventory("party-intake/rows.csv")
    caps = check.inventory("party-prepared/markets.csv")
    sizes = check.inventory("equipped-budget/bounds.csv")
    for key in caps:
        caps[key]["unique"] = sizes[key]["changed"]
    for i, row in enumerate(fixed):
        check.verify_row(
            row,
            i // 3,
            i % 3,
            "plate",
            trace,
            caps,
            profiles=CASE.PROFILES,
            seeds=CASE.SEEDS,
        )
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(
        "job actor index n gain_pp se_pp reference_pp reference_se_pp abs_pp winner reference_winner unresolved reference_unresolved".split()
    )
    gains = {8192: [], 16384: []}
    winners = {8192: 0, 16384: 0}
    uncertain = []
    inputs = vectors("equipped")
    unique = {n: {} for n in gains}
    sets = set()
    for j, indices in enumerate(selected()):
        for i, row in zip(indices, holdout(root, j, indices), strict=True):
            require(
                row["actor"] == new[i]["actor"] and row["audit"] == new[i]["audit"],
                "profile",
            )
            require(
                row["frozen"] == dict(new[i]["frozen"], seed=SEED + j, groups=N),
                "fixed shortlist",
            )
            check.verify_row(
                row,
                i // 3,
                j,
                "plate",
                trace,
                caps,
                profiles=CASE.PROFILES,
                seeds=dict(CASE.SEEDS, plate=SEED + j),
                groups=N,
            )
            # Use only the predeclared independent observation, irrespective
            # of whether its own confidence diagnostic would request more.
            fresh = row["checked"]
            reference = {t["index"]: t for t in fresh["ranking"]}
            top = fresh["ranking"][0]["index"]
            sets.add((j, tuple(sorted(inputs[i, k][1] for k in reference))))
            if fresh["contrasts"]["unresolved"]:
                uncertain.append(i)
            for original in (new[i], fixed[i]):
                c = original["refined"]
                n = c["groups"]
                # Confirmation offsets advance the high half of the seed.
                require((c["seed"] ^ fresh["seed"]) & 0xFFFFFFFF, "different stream")
                leader = c["ranking"][0]["index"]
                winners[n] += int(leader == top)
                for t in c["ranking"]:
                    k = t["index"]
                    ref = reference[k]
                    require(all(t[f] == ref[f] for f in ("price", "lots")), "same cart")
                    if k:
                        delta = abs(t["gain_pct"] - ref["gain_pct"])
                        gains[n].append(delta)
                        # Repeated listings may reproduce the very same gain
                        # observation. Count its profile and both stat vectors once.
                        key = (j, inputs[i, 0][1], inputs[i, k][1])
                        observation = (
                            t["gain_pct"],
                            t["se_pp"],
                            ref["gain_pct"],
                            ref["se_pp"],
                        )
                        require(
                            unique[n].setdefault(key, observation) == observation,
                            "duplicate",
                        )
                        writer.writerow(
                            [
                                i,
                                check.NAMES[j],
                                k,
                                n,
                                t["gain_pct"],
                                t["se_pp"],
                                ref["gain_pct"],
                                ref["se_pp"],
                                delta,
                                leader,
                                top,
                                c["contrasts"]["unresolved"],
                                fresh["contrasts"]["unresolved"],
                            ]
                        )
    print("independent", N, "unresolved", uncertain)
    print("different sets of finalists", len(sets))
    for n, errors in gains.items():
        require(len(errors) == 55, "all five purchases")
        print(
            n,
            "leaders",
            winners[n],
            "of 11",
            "mae_pp",
            round(mean(errors), 6),
            "max_pp",
            round(max(errors), 6),
        )
        differences = []
        z = []
        for x, s, y, t in unique[n].values():
            differences.append(abs(x - y))
            require(hypot(s, t) > 0, "positive uncertainty")
            z.append(abs(x - y) / hypot(s, t))
        print(
            n,
            "distinct",
            len(differences),
            "mae_pp",
            round(mean(differences), 6),
            "max_abs_z",
            round(max(z), 4),
        )


def main():
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE
    fixed = result(root / "fixed", KEY, "plate")
    new = result(root / "runs/equipped", KEY, "plate")
    work(root / "fixed", fixed, "equipped", True)
    work(root / "runs/equipped", new, "equipped")
    work(root / "runs/pinned", result(root / "runs/pinned", KEY, "plate"), "pinned")
    observe(fixed, new)
    if len(sys.argv) > 2:
        with Path(sys.argv[2]).open("w") as out:
            independent(root / "holdout", fixed, new, out)


if __name__ == "__main__":
    main()
