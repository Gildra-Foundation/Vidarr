"""Re-create the inputs, validate raw auction prices and verify the paired rankings."""

import csv
import gzip
from hashlib import sha256
import json
from math import isclose, isfinite
from pathlib import Path
import sys
import tempfile
from record_matrix import N, SEED, SCHEDULE, blob, need, profiles, replay


def allocation(actors, resources, workers):
    # This one-market run fits three live profiles. A sparse refinement wave
    # can use a different worker split from the initial check.
    m = resources
    pending = [i for i, a in enumerate(actors) if "refined" in a]
    need(not m["verification_batches"], "single market")
    need(
        len(m["refinement_workers"]) == len(actors)
        and [i for i, share in enumerate(m["refinement_workers"]) if share] == pending,
        "pending",
    )
    for batch, i in zip(m["refinement_batches"], pending, strict=True):
        need(
            batch["jobs"] == [i]
            and batch["workers"] == m["refinement_workers"][i]
            and batch["reserved_bytes"] == m["request_bytes"][i]
            and batch["before"] == batch["candidates"] == 6
            and batch["vector_groups"] == actors[i]["refined"]["groups"] * 6,
            i,
        )
    lanes = min(workers, 3)
    for indices, grants in [
        (range(len(actors)), m["workers"]),
        (pending, m["refinement_workers"]),
    ]:
        for index in range(0, len(indices), lanes):
            wave = indices[index : index + lanes]
            shares = [grants[i] for i in wave]
            charges = [m["request_bytes"][i] for i in wave]
            need(
                sum(shares) == workers
                and min(shares) > 0
                and max(shares) - min(shares) <= 1
                and min(charges) > 0
                and m["shared_bytes"] + sum(charges) <= m["limit_bytes"],
                (wave, shares),
            )


def records(folder):
    actors = json.loads(gzip.decompress((folder / "actors.json.gz").read_bytes()))
    logs = [
        json.loads(line) for line in (folder / "timing.jsonl").read_text().splitlines()
    ]
    need(len(actors) == SCHEDULE[-1][0], "profiles")
    for t, (count, workers) in zip(logs, SCHEDULE, strict=True):
        m = t["resources"]
        need(
            t["digest"] == sha256(blob(actors[:count])).hexdigest()
            and t["size"] == m["profiles"] == count
            and t["workers"] == workers
            and len(m["workers"]) == count
            and all(0 < k <= workers for k in m["workers"])
            and m["preparations"] == m["captures"] == m["markets"] == 1
            and m["wearer_views"] == count - 2
            and m["prepared_bytes"] <= m["reserved_prepared_bytes"]
            and m["limit_bytes"] == 192 << 20
            and len(m["request_bytes"]) == count
            and 0 < int(t["max_rss_kib"]) <= 192 << 10
            and t["complete"]
            == dict(
                scope=replay.SCOPE,
                complete_market=False,
                jobs=[x["summary"] for x in actors[:count]],
            ),
            (count, workers),
        )
        allocation(actors[:count], m, workers)
    return actors, logs


def check(row, p, market, kits, views):
    d, lots, classes = market
    a, u, f, g = (row[k] for k in ("actor", "audit", "frozen", "summary"))
    level = int(p["level"])
    name = p["profile"]
    kit = kits[p["kit"]]
    stats = kit["stats"]
    need(
        a["profile_sha256"] == u["profile_sha256"] == p["sha256"]
        and a["race"] == p["race"]
        and a["level"] == level
        and a["branch"] == ("Thane" if level == 81 else "Slayer")
        and a["weapons"] == kit["weapons"]
        and a["weapon_dps"] == [x[-1] for x in kit["weapons"]]
        and a["equipped_stats"] == [stats[:2] + [0] + stats[2:]]
        and not a["empty_slots"]
        and a["full_plate"]
        and not a["gear_effects"]
        and a["independent_profile"]
        and not a["excluded_omnium"]
        and not a["consumes_market_stock"],
        name,
    )
    need(
        len(a["owned_variants"]) == 16
        and {
            x["slot"]: "variant/{snapshot}/{realm}/{lot}".format(**x["key"])
            for x in a["owned_variants"]
        }
        == kit["slots"],
        name,
    )
    need(
        u["digest"] == d
        and u["snapshot"] == replay.SNAPSHOT
        and u["realm"] == int(replay.REALM)
        and u["budget"] == int(replay.BUDGET)
        and u["scope"] == replay.SCOPE
        and not u["complete_market"]
        and sum(u["audit"]["reasons"].values()) == u["rows"] == len(lots)
        and u["slot_names"] == replay.SLOTS,
        name,
    )
    race = p["race"].removesuffix("_day").removesuffix("_night")
    view = views[race.replace("_", "") + p["level"]]
    counts = u["audit"]
    need(
        len(counts["ordinary"]) == len(counts["eligible"]) == 16
        and all(0 <= x <= y for x, y in zip(counts["ordinary"], counts["eligible"]))
        and all(
            counts["ordinary"][replay.SLOTS.index(slot)]
            == counts["reasons"][slot]
            == int(view[slot])
            for slot in ("head", "chest")
        )
        and u["rows"] == int(view["rows"])
        and 6 <= f["unique"] <= int(view["limit"]),
        name,
    )
    need(
        f["groups"] == N
        and f["seed"] == SEED
        and f["duration_us"] == 120_000_000
        and f["priority_model"] == "enrage",
        name,
    )
    picks = f["predictions"]
    ids = {x["index"] for x in picks}
    need(
        len(ids) == len(picks) == 5
        and all(0 < i < f["unique"] for i in ids)
        and all(isfinite(x["priority"]) for x in picks)
        and all(x["priority"] >= y["priority"] for x, y in zip(picks, picks[1:])),
        name,
    )
    depth = replay.depth(row["checked"]["ranking"], N)
    need(
        row["checked"]["contrasts"]["next_groups"] == depth
        and g["stage"] == ("refined" if depth else "checked"),
        name,
    )
    rounds = {"checked": (N, SEED)}
    if depth:
        rounds["refined"] = (depth, (SEED + N * (0x9E3779B97F4A7C15 << 32)) % (1 << 64))
    need(set(row) == {"actor", "audit", "frozen", "summary", *rounds}, name)
    for k, (n, seed) in rounds.items():
        current = row[k]
        need(current["groups"] == n and current["seed"] == seed, name)
        scores = current["ranking"]
        index = {v["index"]: v for v in scores}
        need(
            len(scores) == len(index) == 6
            and set(index) == ids | {0}
            and all(x["dps"] >= y["dps"] for x, y in zip(scores, scores[1:]))
            and all(
                index[x["index"]][field] == x[field]
                for x in picks
                for field in ("price", "lots")
            ),
            name,
        )
        pick = index[picks[0]["index"]]
        for x in scores:
            need(
                0 < x["dps"] < float("inf")
                and isclose(
                    x["gain_pct"], 100 * (x["dps"] / index[0]["dps"] - 1), abs_tol=1e-8
                ),
                name,
            )
            replay.check_cart(x, lots, classes, name)
            replay.check_error(x, index[0], x["se_pp"], scores[0], name)
            replay.check_error(x, pick, x["vs_pick"]["se_pp"], scores[0], name)
        replay.check_bands(
            scores,
            pick,
            f["width_se"],
            True if k != g["stage"] else g["unresolved"],
            name,
            current["contrasts"],
        )
    need(
        g["leader"] == scores[0]["index"] and g["no_purchase"] is (g["leader"] == 0),
        name,
    )
    return dict(
        level=level,
        race=p["race"],
        branch=a["branch"],
        inputs=u["audit"]["distinct_inputs"],
        all_rows=u["rows"],
        feasible=f["feasible"],
        unique=f["unique"],
        pick=picks[0]["index"],
        depth=current["groups"],
        leader=g["leader"],
        uncertain=int(g["unresolved"]),
        price=scores[0]["price"],
    )


def verify(records):
    market = replay.market()
    views = {
        r["wearer"].lower(): r
        for r in replay.table(replay.BASE / "racial-haste-market/views.csv")
        if (r["snapshot"], r["realm"]) == (replay.SNAPSHOT, replay.REALM)
    }
    need(len(views) == 36, "census")
    kits = json.loads((replay.BASE / "independent-gear/kits.json").read_bytes())
    with tempfile.TemporaryDirectory() as work:
        cases = list(profiles(Path(work)))
    rows = [
        check(row, p, market, kits, views)
        for row, p in zip(records, cases[: len(records)], strict=True)
    ]
    names = {(r["level"], r["race"]) for r in rows}
    need(len(rows) == len(names), "identity collision")
    if len(rows) == 38:
        need(
            all(
                (level, race) in names
                for level in (81, 90)
                for race in ("orc", "troll")
            ),
            "missing active racial",
        )
    return rows


if __name__ == "__main__":
    actors, logs = records(Path(sys.argv[1]))
    rows = verify(actors)
    if len(sys.argv) > 2:
        print(
            "jobs",
            len(rows),
            "refined",
            sum(r["depth"] > N for r in rows),
            "unresolved",
            sum(r["uncertain"] for r in rows),
        )
        print("profiles workers wall_s CPU_s peak_MiB")
        for t in logs:
            print(
                t["size"],
                t["workers"],
                round(float(t["wall_s"]), 4),
                round(float(t["user_s"]) + float(t["sys_s"]), 4),
                round(int(t["max_rss_kib"]) / 1024, 3),
            )
    else:
        writer = csv.DictWriter(sys.stdout, rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
