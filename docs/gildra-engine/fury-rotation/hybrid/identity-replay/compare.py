"""Audit one independent plate/control pair. Run from standalone/retail-market."""

import csv
import gzip
from hashlib import sha256
import json
from math import isclose, isfinite, sqrt
from pathlib import Path
import sys

BASE = Path(__file__).resolve().parent.parent
INPUT = BASE / "independent-market/inputs"
sys.path[:0] = [str(BASE / p) for p in ("party-market", "independent-market")]
from check import check_bands, inventory, require, table
from record import FIX, JOBS, SEEDS
from profiles import RACES, SOURCES

JOB = 11
SNAPSHOT, REALM, BUDGET = JOBS[JOB].split("/")
SCOPE = "fury_plain_head_chest"
SLOTS = "head neck shoulders chest waist legs feet wrists hands finger1 finger2 trinket1 trinket2 back main_hand off_hand".split()


def market():
    folder = FIX / SNAPSHOT
    manifest, classes, requirements = [
        (folder / f).read_bytes()
        for f in ("manifest.json", "classes.json.gz", "requirements.json.gz")
    ]
    require(
        [sha256(b).hexdigest() for b in (manifest, classes, requirements)]
        == json.loads(Path("captures.json").read_bytes())[SNAPSHOT],
        SNAPSHOT,
    )
    (meta,) = [v for v in json.loads(manifest)["files"] if v["id"] == int(REALM)]
    raw = gzip.decompress((folder / f"{REALM}.json.gz").read_bytes())
    auctions = json.loads(raw)["auctions"]
    lots = {a["id"]: a for a in auctions}
    require(
        sha256(raw).hexdigest() == meta["sha256"]
        and len(lots) == len(auctions) == meta["rows"],
        REALM,
    )
    return meta["sha256"], lots, json.loads(gzip.decompress(classes))["items"]


def read_runs(root):
    times = table(root / "time.csv")
    logs = [json.loads(v) for v in (root / "resources.jsonl").read_text().splitlines()]
    # record.py stores one JSON per mode and requires each replay to be
    # identical. Verify every recorded digest. Repeats time the same samples.
    require(len(times) in (2, 6), "expected one smoke pair or three precision pairs")
    result = {}
    for run, (cost, log) in enumerate(zip(times, logs, strict=True)):
        mode = ("plate", "control")[run % 2]
        raw = (root / f"{mode}-{JOB}.json").read_bytes()
        rows = json.loads(raw)
        require(
            sha256(raw).hexdigest() == cost["digest"]
            and cost["mode"] == mode
            and int(cost["jobs"]) == JOB
            and int(cost["resident"]) == 3
            and int(cost["run"]) == log["run"] == run,
            mode,
        )
        require(
            log["complete"]
            == dict(
                complete_market=False, scope=SCOPE, jobs=[r["summary"] for r in rows]
            ),
            mode,
        )
        resources = log["resources"]
        require(
            resources["profiles"] == resources["wearer_views"] == len(rows) == 16
            and resources["captures"]
            == resources["markets"]
            == resources["preparations"]
            == 1,
            mode,
        )
        result[mode] = rows
    return result["plate"], result["control"]


def check_input(case, record, kit, proof, digest, count, trace, shape):
    key, level, race = case["profile"], int(case["level"]), case["race"]
    raw = (INPUT / key).read_bytes()
    actor, audit = record["actor"], record["audit"]
    require(
        sha256(raw).hexdigest()
        == case["sha256"]
        == audit["profile_sha256"]
        == actor["profile_sha256"],
        key,
    )
    (source,) = [p for p in SOURCES if p.name == case["talents"]]
    (talents,) = [
        s for s in source.read_text().splitlines() if s.startswith("talents=")
    ]
    require(
        raw.decode().splitlines()
        == [
            f'warrior="Independent-{level}-{race}"',
            f"level={level}",
            "spec=fury",
            f"race={race}",
            talents,
            *(f"{k}={v}" for k, v in kit["slots"].items()),
        ],
        key,
    )
    stats = kit["stats"]
    require(
        actor
        == dict(
            profile_sha256=case["sha256"],
            level=level,
            race=race,
            branch="Thane" if level == 81 else "Slayer",
            independent_profile=True,
            full_plate=True,
            consumes_market_stock=False,
            gear_effects=False,
            preserve_replaced_enhancements=False,
            excluded_omnium=[],
            empty_slots=[],
            equipped_stats=[stats[:2] + [0] + stats[2:]],
            weapons=kit["weapons"],
            weapon_dps=[v[-1] for v in kit["weapons"]],
            owned_variants=[proof[slot]["source"] for slot in sorted(SLOTS)],
        ),
        key,
    )
    require(
        audit["snapshot"] == SNAPSHOT
        and audit["realm"] == int(REALM)
        and audit["budget"] == int(BUDGET)
        and audit["region"] == "us"
        and audit["digest"] == digest
        and audit["slot_names"] == SLOTS
        and audit["complete_market"] is False
        and audit["scope"] == SCOPE,
        key,
    )
    # Independent counts for this realm and level. Equipped stats can change
    # deduplication, so the control itself must enumerate all unique IDs.
    ref = SNAPSHOT, REALM, ("BloodElf81" if level == 81 else "Dwarf90")
    counts = audit["audit"]
    reasons = counts["reasons"]
    require(
        sum(reasons.values()) == count == audit["rows"] == int(trace[ref]["rows"])
        and counts["distinct_inputs"] == int(trace[ref]["variants"]),
        key,
    )
    require(
        all(
            reasons.get(x, 0) == int(trace[ref][x])
            for x in ("head", "chest", "required_level")
        ),
        key,
    )
    require(
        len(counts["ordinary"]) == len(counts["eligible"]) == 16
        and all(0 <= x <= y for x, y in zip(counts["ordinary"], counts["eligible"]))
        and all(
            counts["ordinary"][SLOTS.index(s)] == reasons[s] for s in ("head", "chest")
        ),
        key,
    )
    require(record["frozen"]["feasible"] == int(shape[ref]["feasible"]), key)


def check_cart(row, lots, classes, key):
    head, chest = row["lots"]
    require(
        all(
            type(i) is int and i >= 0 for i in (head, chest, row["price"], row["index"])
        ),
        key,
    )
    require(
        (head != chest or head == 0)
        and ((head, chest) == (0, 0)) == (row["index"] == 0),
        key,
    )
    price = 0
    for lot, slots in ((head, (1,)), (chest, (5, 20))):
        if not lot:
            continue
        auction = lots[lot]
        live, base = classes[str(auction["item"]["id"])]
        require(
            live == base
            and live[:2] == [4, 4]
            and live[2] in slots
            and auction["quantity"] == 1
            and auction["buyout"] > 0,
            key,
        )
        price += auction["buyout"]
    require(price == row["price"] <= int(BUDGET), key)


def check_error(row, base, pp, leader, key):
    """Bound the ratio SE, then reconcile any shared direct contrast."""
    ratio = row["dps"] / base["dps"]
    a, b = row["se"], base["se"]
    # Recover SE(A - ratio*B) from the linearized percentage gain.
    error = pp * base["dps"] / 100
    require(abs(a - ratio * b) - 1e-8 <= error <= a + ratio * b + 1e-8, key)
    if row is base:
        require(abs(pp) <= 1e-8, key)
    if row is leader or base is leader:
        # Eliminate cov(A,B) between var(A-ratio*B) and var(A-B).
        other = base if row is leader else row
        direct = other["vs_leader"]["se_dps"]
        variance = (error**2 + (ratio - 1) * (a**2 - ratio * b**2)) / ratio
        require(isclose(variance, direct**2, abs_tol=1e-10 * max(1, a**2, b**2)), key)


def depth(rows, groups):
    factor = 0
    for r in rows[1:]:
        gap, se = -r["vs_leader"]["delta_dps"], r["vs_leader"]["se_dps"]
        if gap <= 3.2 / sqrt(2) * se:
            factor = 4
        elif gap <= 3.2 * se:
            factor = max(factor, 2)
    return factor * groups or None


def verify(
    plate,
    control,
    groups,
    lots,
    classes,
    key,
    *,
    plate_seed=SEEDS["plate"],
    control_groups=None,
):
    if control_groups is None:
        control_groups = groups
    f = plate["frozen"]
    require(all(plate[k] == control[k] for k in ("actor", "audit")), key)
    require(
        control["frozen"] == dict(f, seed=SEEDS["control"], groups=control_groups)
        and f["seed"] == plate_seed != SEEDS["control"],
        key,
    )
    require(
        f["width_se"] == 2
        and f["groups"] == groups >= 2
        and f["duration_us"] == 120_000_000
        and f["batch_size"] == 32
        and 6 < f["unique"] <= f["feasible"],
        key,
    )
    picks = f["predictions"]
    ids = {x["index"] for x in picks}
    require(len(ids) == len(picks) == 5 and all(0 < i < f["unique"] for i in ids), key)
    require(
        all(isfinite(p["priority"]) for p in picks)
        and all(x["priority"] >= y["priority"] for x, y in zip(picks, picks[1:])),
        key,
    )
    require(
        control["summary"] == {"stage": "control"}
        and set(control) == {"actor", "audit", "frozen", "summary", "control"},
        key,
    )
    meta = plate["summary"]
    next_groups = depth(plate["checked"]["ranking"], groups)
    require(
        plate["checked"]["contrasts"]["next_groups"] == next_groups
        and meta["stage"] == ("refined" if next_groups else "checked"),
        key,
    )
    steps = ["checked", "refined"] if next_groups else ["checked"]
    require(set(plate) == {"actor", "audit", "frozen", "summary", *steps}, key)
    fresh = (f["seed"] + groups * (0x9E3779B97F4A7C15 << 32)) % 2**64
    for step in ["control", *steps]:
        full = step == "control"
        result = control[step] if full else plate[step]
        if step == "refined":
            require(
                result["seed"] == fresh
                and fresh not in (plate_seed, SEEDS["control"])
                and result["groups"] == next_groups
                and "next_groups" not in result["contrasts"],
                key,
            )
        else:
            require(
                result["seed"] == (SEEDS["control"] if full else plate_seed)
                and result["groups"] == (control_groups if full else groups),
                key,
            )
        rows = result["ranking"]
        index = {x["index"]: x for x in rows}
        require(
            len(index) == len(rows)
            and index.keys() == (set(range(f["unique"])) if full else ids | {0}),
            key,
        )
        require(
            len({tuple(x["lots"]) for x in rows}) == len(rows)
            and all(x["dps"] >= y["dps"] for x, y in zip(rows, rows[1:])),
            key,
        )
        for r in rows:
            require(
                0 < r["dps"] < float("inf")
                and 0 <= r["se"] < float("inf")
                and 0 <= r["se_pp"] < float("inf")
                and isclose(
                    r["gain_pct"], 100 * (r["dps"] / index[0]["dps"] - 1), abs_tol=1e-8
                ),
                key,
            )
            check_cart(r, lots, classes, key)
            check_error(r, index[0], r["se_pp"], None if full else rows[0], key)
            if not full:
                check_error(
                    r, index[picks[0]["index"]], r["vs_pick"]["se_pp"], rows[0], key
                )
        require(
            all(p[k] == index[p["index"]][k] for p in picks for k in ("price", "lots")),
            key,
        )
        if full:
            require(
                "contrasts" not in result and all("vs_leader" not in r for r in rows),
                key,
            )
            check_bands(rows, None, f["width_se"], None, key)
        else:
            check_bands(
                rows,
                index[picks[0]["index"]],
                f["width_se"],
                True if step != meta["stage"] else meta["unresolved"],
                key,
                result["contrasts"],
            )
    require(
        meta["leader"] == rows[0]["index"]
        and meta["no_purchase"] is (meta["leader"] == 0),
        key,
    )


def summarize(case, plate, control):
    stage = plate["summary"]["stage"]
    verified = plate[stage]
    rows = verified["ranking"]
    full = control["control"]["ranking"]
    by_id = {r["index"]: r for r in full}
    ids = {r["index"] for r in rows}
    outside = [r for r in full if r["index"] not in ids]
    leader, best = rows[0]["index"], full[0]["index"]
    purchase = next(r["index"] for r in full if r["index"])
    differences = [
        abs(r["gain_pct"] - by_id[r["index"]]["gain_pct"]) for r in rows if r["index"]
    ]
    direct = verified["contrasts"]

    def upper(r):
        pair = r["vs_leader"]
        return pair["delta_dps"] + direct["width_se"] * pair["se_dps"]

    threat = max(rows[1:], key=upper)
    pair = threat["vs_leader"]
    return dict(
        **{k: case[k] for k in ("profile", "race", "level", "kit", "talents")},
        groups=plate["frozen"]["groups"],
        stage=stage,
        final_groups=verified["groups"],
        unique=len(full),
        plate_leader=leader,
        control_leader=best,
        leader_match=int(leader == best),
        control_purchase=purchase,
        top5_purchase=int(purchase in ids),
        top5_with_keep=int(best in ids),
        regret_pp=full[0]["gain_pct"] - by_id[leader]["gain_pct"],
        outsiders=len(outside),
        best_outside=outside[0]["index"],
        outside_vs_choice_pp=outside[0]["gain_pct"] - by_id[leader]["gain_pct"],
        control_contenders=sum(r["contender"] for r in full),
        outside_contenders=sum(r["contender"] for r in outside),
        unresolved=int(direct["unresolved"]),
        fixed_unresolved=int(direct["fixed_reference_unresolved"]),
        challenger=threat["index"],
        delta_dps=pair["delta_dps"],
        se_dps=pair["se_dps"],
        upper_3_2se_dps=upper(threat),
        matched_purchases=len(differences),
        sum_abs_pp=sum(differences),
        mae_pp=sum(differences) / len(differences),
        max_abs_pp=max(differences),
    )


def compare(root):
    cases = table(INPUT / "cases.csv")
    require(
        {(int(c["level"]), c["race"]) for c in cases}
        == {(n, r) for n in (81, 90) for r in RACES},
        "cases",
    )
    kits = json.loads((BASE / "independent-gear/kits.json").read_bytes())
    scan = json.loads((BASE / "independent-gear/scan.json").read_bytes())
    proofs = {t["key"]: t["proof"] for rows in scan for t in rows if "key" in t}
    trace, shape = inventory("party-intake/rows.csv"), inventory(
        "party-prepared/markets.csv"
    )
    digest, lots, classes = market()
    plates, controls = read_runs(root)
    groups = plates[0]["frozen"]["groups"]
    output = []
    for case, plate, control in zip(cases, plates, controls, strict=True):
        kit = case["kit"]
        check_input(
            case, plate, kits[kit], proofs[kit], digest, len(lots), trace, shape
        )
        verify(plate, control, groups, lots, classes, case["profile"])
        output.append(summarize(case, plate, control))
    writer = csv.DictWriter(
        sys.stdout, fieldnames=output[0].keys(), lineterminator="\n"
    )
    writer.writeheader()
    writer.writerows(output)


if __name__ == "__main__":
    compare(Path(sys.argv[1]))
