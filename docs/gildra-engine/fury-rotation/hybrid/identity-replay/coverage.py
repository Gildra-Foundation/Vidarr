"""Audit the entire small-depth queue and link it to independent market scans."""

import csv
from hashlib import sha256
import json
from math import isclose
from pathlib import Path
import sys
import gzip

from collect import CASES, HERE, r
from compare import check_bands, check_cart, depth, require, table, SLOTS, SCOPE


def check_run(root):
    jobs = "+".join(str(i) for i in range(14))
    file = root / f"plate-{jobs}.json"
    raw = (
        file.read_bytes()
        if file.exists()
        else gzip.decompress(file.with_suffix(".json.gz").read_bytes())
    )
    rows = json.loads(raw)
    require(len(rows) == 224, "coverage")
    times = table(root / "time.csv")
    logs = [json.loads(v) for v in (root / "resources.jsonl").read_text().splitlines()]
    for i, (n, t, l) in enumerate(zip([3, 1], times, logs, strict=True)):
        require(
            t["mode"] == "plate"
            and t["jobs"] == jobs
            and int(t["resident"]) == n
            and int(t["run"]) == l["run"] == i
            and t["digest"] == sha256(raw).hexdigest(),
            "run",
        )
        res = l["resources"]
        require(
            res["prepared_bytes"]
            <= res["reserved_prepared_bytes"]
            < res["shared_bytes"]
            < res["limit_bytes"]
            == 192 << 20
            and res["preparations"] == res["markets"] == 14
            and res["wearer_views"] == 224
            and res["profiles"] == 16
            and res["captures"] == 5,
            "resources",
        )
        require(
            l["complete"]
            == dict(
                scope=SCOPE, complete_market=False, jobs=[v["summary"] for v in rows]
            ),
            "completion",
        )
    return rows


def verify_row(row, case, view, manifest, lots, classes):
    actor = row["actor"]
    audit = row["audit"]
    k = case["profile"], view["snapshot"], view["realm"]
    require(
        actor["profile_sha256"] == case["sha256"] == audit["profile_sha256"]
        and actor["independent_profile"]
        and actor["full_plate"]
        and not actor["empty_slots"]
        and actor["race"] == case["race"]
        and actor["level"] == int(case["level"]),
        k,
    )
    require(
        audit["snapshot"] == k[1]
        and audit["realm"] == int(k[2])
        and audit["slot_names"] == SLOTS
        and audit["budget"] == 12_500_000
        and audit["scope"] == SCOPE
        and audit["complete_market"] is False,
        k,
    )
    counts = audit["audit"]
    require(
        audit["digest"] == manifest["sha256"]
        and audit["rows"]
        == manifest["rows"]
        == sum(counts["reasons"].values())
        == int(view["rows"])
        == len(lots),
        k,
    )
    require(
        all(
            counts["reasons"].get(name, 0)
            == int(view[name])
            == counts["ordinary"][SLOTS.index(name)]
            for name in ("head", "chest")
        ),
        k,
    )
    forecast = row["frozen"]
    require(
        forecast["seed"] == r.SEEDS["plate"]
        and forecast["groups"] == 32
        and forecast["duration_us"] == 120_000_000
        and 6 <= forecast["unique"] <= min(int(view["limit"]), forecast["feasible"]),
        k,
    )
    ids = {p["index"] for p in forecast["predictions"]}
    require(
        len(ids) == len(forecast["predictions"]) == 5
        and all(0 < i < forecast["unique"] for i in ids),
        k,
    )
    next_groups = depth(row["checked"]["ranking"], 32)
    meta = row["summary"]
    require(
        row["checked"]["contrasts"]["next_groups"] == next_groups
        and meta["stage"] == ("refined" if next_groups else "checked"),
        k,
    )
    for stage in (["checked", "refined"] if next_groups else ["checked"]):
        scores = row[stage]
        require(scores["groups"] == (32 if stage == "checked" else next_groups), k)
        ranking = scores["ranking"]
        index = {v["index"]: v for v in ranking}
        require(len(ranking) == 6 and set(index) == ids | {0}, k)
        for val in ranking:
            check_cart(val, lots, classes, k)
            require(
                isclose(
                    val["gain_pct"],
                    100 * (val["dps"] / index[0]["dps"] - 1),
                    abs_tol=1e-8,
                ),
                k,
            )
        for p in forecast["predictions"]:
            require(all(index[p["index"]][f] == p[f] for f in ["price", "lots"]), k)
        check_bands(
            ranking,
            index[forecast["predictions"][0]["index"]],
            2,
            True if stage != meta["stage"] else meta["unresolved"],
            k,
            scores["contrasts"],
        )
    require(
        meta["leader"] == ranking[0]["index"]
        and meta["no_purchase"] is (meta["leader"] == 0),
        k,
    )


def audit(root):
    rows = check_run(root)
    views = {
        (v["snapshot"], v["realm"], v["wearer"]): v
        for v in table(HERE.parent / "independent-bounds/views.csv")
    }
    require(len(views) == 224, "views")
    pins = json.loads(Path("captures.json").read_bytes())
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        "snapshot realm rows actors head chest feasible unique checked refined unresolved".split()
    )
    for i, job in enumerate(r.JOBS):
        snapshot, realm, _ = job.split("/")
        folder = r.FIX / snapshot
        data = [
            (folder / name).read_bytes()
            for name in ("manifest.json", "classes.json.gz", "requirements.json.gz")
        ]
        require([sha256(d).hexdigest() for d in data] == pins[snapshot], snapshot)
        classes = json.loads(gzip.decompress(data[1]))["items"]
        (manifest,) = [m for m in json.loads(data[0])["files"] if m["id"] == int(realm)]
        raw = gzip.decompress((folder / f"{realm}.json.gz").read_bytes())
        require(sha256(raw).hexdigest() == manifest["sha256"], job)
        lots = {l["id"]: l for l in json.loads(raw)["auctions"]}
        part = rows[16 * i : 16 * (i + 1)]
        for j, (row, case) in enumerate(zip(part, CASES, strict=True)):
            wearer = case["race"].title().replace("_", "") + case["level"]
            require(row["actor"] == rows[j]["actor"], case["profile"])
            verify_row(
                row, case, views.pop((snapshot, realm, wearer)), manifest, lots, classes
            )
        writer.writerow(
            [
                snapshot,
                realm,
                len(lots),
                len(part),
                *(
                    sum(v["audit"]["audit"]["reasons"].get(k, 0) for v in part)
                    for k in ["head", "chest"]
                ),
                *(sum(v["frozen"][k] for v in part) for k in ["feasible", "unique"]),
                *(sum(k in v for v in part) for k in ["checked", "refined"]),
                sum(v["summary"]["unresolved"] for v in part),
            ]
        )
    require(not views, "incomplete")


if __name__ == "__main__":
    audit(Path(sys.argv[1]))
