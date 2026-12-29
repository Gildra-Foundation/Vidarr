"""Audit raw files and build per-profile CSV without running the solver."""

import csv
from hashlib import sha256
import json
from math import isclose, isfinite
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from record_cli import CONTROL, SEEDS, GROUPS, SCHEDULE, generate, replay


def raw(root):
    logs = [json.loads(v) for v in (root / "runs.jsonl").read_text().splitlines()]
    result = {}
    for (mode, workers), log in zip(SCHEDULE, logs, strict=True):
        content = (root / f"{mode}.json").read_bytes()
        rows = json.loads(content)
        mem = log["resources"]
        replay.require(
            (mode, workers) == (log["mode"], log["workers"])
            and log["digest"] == sha256(content).hexdigest()
            and log["complete"]
            == dict(
                complete_market=False,
                scope=replay.SCOPE,
                jobs=[r["summary"] for r in rows],
            )
            and mem["profiles"] == len(rows) == 6
            and mem["wearer_views"] == 4
            and mem["markets"] == mem["captures"] == mem["preparations"] == 1
            and mem["limit_bytes"] == 192 * 1024**2
            and 0 < log["max_rss_kib"] <= 192 * 1024
            and all(0 < n <= workers for n in mem["workers"])
            and len(mem["workers"]) == 6
            and float(log["wall_s"]) > 0
            and float(log["user_s"]) > 0
            and float(log["sys_s"]) >= 0,
            mode,
        )
        result[mode] = rows
    return result["plate"], result["control"]


def check(case, p, c, kits, proof, digest, lots, classes, profile):
    name = case["profile"]
    level = int(case["level"])
    ident = case["race"]
    kit = kits[case["kit"]]
    actor = p["actor"]
    audit = p["audit"]
    require = replay.require
    require(all(p[k] == c[k] for k in ("actor", "audit")), name)
    require(
        actor["profile_sha256"]
        == audit["profile_sha256"]
        == case["sha256"]
        == sha256(profile.read_bytes()).hexdigest(),
        name,
    )
    lines = profile.read_text().splitlines()
    start = lines.index(next(x for x in lines if x.startswith("talents=")))
    require(
        lines[3:start]
        == (
            ["race=gnome"]
            if ident == "gnome"
            else ["race=night_elf", "time_of_day=" + ident.split("_")[-1]]
        ),
        name,
    )
    require(lines[start + 1 :] == [f"{k}={v}" for k, v in kit["slots"].items()], name)
    require(
        actor["level"] == level
        and actor["branch"] == ("Thane" if level == 81 else "Slayer")
        and actor["race"] == ident
        and actor["weapons"] == kit["weapons"]
        and actor["full_plate"]
        and actor["independent_profile"]
        and not actor["gear_effects"]
        and not actor["excluded_omnium"]
        and actor["owned_variants"]
        == [proof[s]["source"] for s in sorted(replay.SLOTS)],
        name,
    )
    counts = audit["audit"]
    require(
        audit["snapshot"] == replay.SNAPSHOT
        and audit["realm"] == int(replay.REALM)
        and audit["digest"] == digest
        and audit["budget"] == int(replay.BUDGET)
        and sum(counts["reasons"].values()) == len(lots) == audit["rows"]
        and audit["scope"] == replay.SCOPE
        and audit["complete_market"] is False,
        name,
    )
    f = p["frozen"]
    require(
        f["priority_model"] == "enrage"
        and f["groups"] == GROUPS
        and f["seed"] == SEEDS["plate"] != SEEDS["control"],
        name,
    )
    # The control's own priority ordering is never used for filtering.
    require(
        {
            k: v
            for k, v in f.items()
            if k not in ("priority_model", "predictions", "seed", "groups")
        }
        == {
            k: v
            for k, v in c["frozen"].items()
            if k not in ("predictions", "seed", "groups")
        },
        name,
    )
    picks = f["predictions"]
    ids = {v["index"] for v in picks}
    require(
        len(ids) == len(picks) == 5
        and 0 not in ids
        and all(a["priority"] >= b["priority"] for a, b in zip(picks, picks[1:])),
        name,
    )
    require(
        p["summary"]["stage"] == "checked" and c["summary"] == dict(stage="control"),
        name,
    )
    for result, mode, n in (
        (c["control"], "control", CONTROL),
        (p["checked"], "plate", GROUPS),
    ):
        full = mode == "control"
        require(result["groups"] == n and result["seed"] == SEEDS[mode], name)
        rows = result["ranking"]
        index = {v["index"]: v for v in rows}
        require(
            len(index) == len(rows)
            and set(index) == (set(range(f["unique"])) if full else ids | {0})
            and all(a["dps"] >= b["dps"] for a, b in zip(rows, rows[1:])),
            name,
        )
        require(
            all(v[k] == index[v["index"]][k] for v in picks for k in ("price", "lots")),
            name,
        )
        for v in rows:
            require(
                0 < v["dps"] < float("inf")
                and isfinite(v["se"])
                and v["se"] >= 0
                and isclose(
                    v["gain_pct"], 100 * (v["dps"] / index[0]["dps"] - 1), abs_tol=1e-8
                ),
                name,
            )
            replay.check_cart(v, lots, classes, name)
            replay.check_error(v, index[0], v["se_pp"], None if full else rows[0], name)
        if full:
            replay.check_bands(rows, None, f["width_se"], None, name)
        else:
            require(
                replay.depth(rows, n) is None
                and result["contrasts"]["next_groups"] is None
                and p["summary"]["leader"] == rows[0]["index"]
                and p["summary"]["no_purchase"] is (rows[0]["index"] == 0),
                name,
            )
            replay.check_bands(
                rows,
                index[picks[0]["index"]],
                f["width_se"],
                p["summary"]["unresolved"],
                name,
                result["contrasts"],
            )


def verify(root):
    plates, controls = raw(root)
    base = replay.BASE
    kits = json.loads((base / "independent-gear/kits.json").read_bytes())
    proofs = {
        t["key"]: t["proof"]
        for rows in json.loads((base / "independent-gear/scan.json").read_bytes())
        for t in rows
        if "key" in t
    }
    digest, lots, classes = replay.market()
    summary = []
    rankings = {}
    with TemporaryDirectory() as work:
        # Reconstruct the exact input files in a private location and use
        # identity-replay's existing slot, auction, ranking and paired SE checks.
        source = Path(work)
        for case, p, c in zip(generate(source), plates, controls, strict=True):
            key = case["kit"]
            check(
                case,
                p,
                c,
                kits,
                proofs[key],
                digest,
                lots,
                classes,
                source / case["profile"],
            )
            row = replay.summarize(case, p, c)
            final = p[row["stage"]]["ranking"]
            full = c["control"]["ranking"]
            gains = {v["index"]: v["gain_pct"] for v in full}
            summary.append(
                dict(
                    **row,
                    sha256=case["sha256"],
                    over_0_2_pp=sum(
                        abs(gains[v["index"]] - v["gain_pct"]) > 0.2
                        for v in final
                        if v["index"] != 0
                    ),
                    abs_leader_gap_pct=100 * abs(final[0]["dps"] / full[0]["dps"] - 1),
                    plate_dps=final[0]["dps"],
                    control_dps=full[0]["dps"],
                    equipped_dps=next(v["dps"] for v in full if v["index"] == 0),
                )
            )
            rankings[case["race"], case["level"]] = (
                p["frozen"],
                p["checked"],
                final,
                full,
            )
    for level in ("81", "90"):
        day, night = [rankings["night_elf_" + t, level] for t in ("day", "night")]
        replay.require(
            day[0] != night[0] and day[1] != night[1] and day[3] != night[3], level
        )
    return summary


if __name__ == "__main__":
    rows = verify(Path(sys.argv[1]))
    out = csv.DictWriter(sys.stdout, fieldnames=rows[0].keys(), lineterminator="\n")
    out.writeheader()
    out.writerows(rows)
