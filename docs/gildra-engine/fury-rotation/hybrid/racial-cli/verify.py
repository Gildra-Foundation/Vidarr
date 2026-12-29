"""Audit raw files and build per-profile CSV without running the solver."""

import csv
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from record_cli import GROUPS, SCHEDULE, generate, replay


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
            and mem["profiles"] == mem["wearer_views"] == len(rows) == 12
            and mem["markets"] == mem["captures"] == mem["preparations"] == 1
            and mem["limit_bytes"] == 192 * 1024**2
            and 0 < log["max_rss_kib"] <= 192 * 1024
            and all(0 < n <= workers for n in mem["workers"])
            and len(mem["workers"]) == 12
            and float(log["wall_s"]) > 0
            and float(log["user_s"]) > 0
            and float(log["sys_s"]) >= 0,
            mode,
        )
        result[mode] = rows
    return result["plate"], result["control"]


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
    trace = replay.inventory("party-intake/rows.csv")
    shape = replay.inventory("party-prepared/markets.csv")
    digest, lots, classes = replay.market()
    summary = []
    rankings = {}
    with TemporaryDirectory() as work:
        # Reconstruct the exact input files in a private location and use
        # identity-replay's existing slot, auction, ranking and paired SE checks.
        source = Path(work)
        for case, p, c in zip(generate(source), plates, controls, strict=True):
            key = case["kit"]
            replay.check_input(
                dict(case, profile=source / case["profile"]),
                p,
                kits[key],
                proofs[key],
                digest,
                len(lots),
                trace,
                shape,
            )
            replay.verify(p, c, GROUPS, lots, classes, case["profile"])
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
        for name in ("pandaren", "dracthyr"):
            replay.require(
                rankings[name + "_alliance", level] == rankings[name + "_horde", level],
                (level, name),
            )
    return summary


if __name__ == "__main__":
    rows = verify(Path(sys.argv[1]))
    out = csv.DictWriter(sys.stdout, fieldnames=rows[0].keys(), lineterminator="\n")
    out.writeheader()
    out.writerows(rows)
