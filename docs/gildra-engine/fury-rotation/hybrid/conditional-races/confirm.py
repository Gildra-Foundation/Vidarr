"""Additional independent estimates of the same, already frozen five purchases."""

import csv
from hashlib import sha256
import json
from math import hypot, isclose
from pathlib import Path
import sys
import record_cli as record
from verify import verify, raw

SEEDS = (67600111, 67600112)
N = 4096
need = record.replay.require


def collect(binary, folder):
    record.GROUPS = N
    record.SCHEDULE = [("plate", 8)]
    folder.mkdir()
    for seed in SEEDS:
        record.SEEDS = dict(plate=seed)
        record.collect(binary, folder / str(seed))


def audit(original, folder):
    summary = verify(original)
    reference, _ = raw(original)
    runs = []
    for seed in SEEDS:
        path = folder / str(seed)
        blob = (path / "plate.json").read_bytes()
        rows = json.loads(blob)
        t = json.loads((path / "runs.jsonl").read_bytes())
        need(
            t["digest"] == sha256(blob).hexdigest()
            and t["workers"] == 8
            and t["complete"]["jobs"] == [x["summary"] for x in rows]
            and not t["complete"]["complete_market"]
            and t["resources"]["wearer_views"] == 4
            and t["resources"]["limit_bytes"] == 192 << 20
            and len(rows) == len(reference),
            seed,
        )
        scores = []
        for old, row in zip(reference, rows, strict=True):
            need(
                all(old[k] == row[k] for k in ("actor", "audit"))
                and row["frozen"] == dict(old["frozen"], seed=seed, groups=N),
                seed,
            )
            result = row["checked"]
            need(
                result["seed"] == seed
                and result["groups"] == N
                and row["summary"]["stage"] == "checked",
                seed,
            )
            order = result["ranking"]
            index = {x["index"]: x for x in order}
            need(
                set(index) == {x["index"] for x in old["checked"]["ranking"]}
                and len(order) == len(index),
                seed,
            )
            need(
                row["summary"]["leader"] == order[0]["index"]
                and row["summary"]["no_purchase"] is (order[0]["index"] == 0),
                seed,
            )
            need(
                record.replay.depth(order, N) is None
                and result["contrasts"]["next_groups"] is None,
                seed,
            )
            pick = row["frozen"]["predictions"][0]["index"]
            record.replay.check_bands(
                order,
                index[pick],
                row["frozen"]["width_se"],
                row["summary"]["unresolved"],
                seed,
                result["contrasts"],
            )
            for x in old["checked"]["ranking"]:
                y = index[x["index"]]
                need(
                    x["lots"] == y["lots"]
                    and x["price"] == y["price"]
                    and isclose(
                        y["gain_pct"],
                        100 * (y["dps"] / index[0]["dps"] - 1),
                        abs_tol=1e-8,
                    ),
                    seed,
                )
                record.replay.check_error(y, index[0], y["se_pp"], order[0], seed)
            scores.append(index)
        runs.append(scores)
    for result, first, second in zip(summary, *runs, strict=True):
        for i in first:
            x, y = first[i], second[i]
            se = hypot(x["se_pp"], y["se_pp"])
            diff = x["gain_pct"] - y["gain_pct"]
            yield dict(
                profile=result["profile"],
                index=i,
                leader_a=int(i == next(iter(first))),
                leader_b=int(i == next(iter(second))),
                leader_control=int(i == result["control_leader"]),
                gain_a=x["gain_pct"],
                gain_b=y["gain_pct"],
                delta_pp=diff,
                se_pp=se,
                outside=int(abs(diff) > 1.96 * se),
            )


if __name__ == "__main__":
    if sys.argv[1] == "run":
        collect(Path(sys.argv[2]).resolve(), Path(sys.argv[3]))
    else:
        rows = list(audit(Path(sys.argv[1]), Path(sys.argv[2])))
        out = csv.DictWriter(sys.stdout, rows[0], lineterminator="\n")
        out.writeheader()
        out.writerows(rows)
