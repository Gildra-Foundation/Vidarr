"""Measure native finalist agreement separately from raw one-swap gain error."""

import csv
from collections import defaultdict
import json
from pathlib import Path
from statistics import mean
import sys
from .fury_confirm import contenders
from .fury_verify import results, shortlist


def write(path, rows):
    with path.open("w") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def error_rows(out):
    data = results(out / "screen")
    checks = confirmed(out / "confirm.jsonl")
    for mode in ("rank", "fast"):
        groups = defaultdict(list)
        seen = set()
        with (out / mode / "rank.jsonl").open() as source:
            for line in source:
                cmd, row, dps, base = json.loads(line)
                actual, ref, _ = data[(cmd,)]
                diff = 100 * (dps / base - actual / ref)
                metrics = (diff, 100 * abs(dps / actual - 1))
                groups[row[3]].append(metrics)
                groups["ALL"].append(metrics)
                if (cmd,) in checks and cmd not in seen:
                    seen.add(cmd)
                    native = checks[(cmd,)]["dps"]
                    delta = 100 * (dps / base - native / checks[()]["dps"])
                    groups["CONFIRMED"].append((delta, 100 * abs(dps / native - 1)))
        for slot, metrics in sorted(groups.items()):
            changes, absolute = zip(*metrics)
            yield dict(
                mode=mode,
                slot=slot,
                rows=len(metrics),
                rust_base=round(base, 2),
                simc_base=round(checks[()]["dps"] if slot == "CONFIRMED" else ref, 2),
                bias_pp=round(mean(changes), 5),
                mae_pp=round(mean(map(abs, changes)), 5),
                max_pp=round(max(map(abs, changes)), 5),
                mean_dps_error_pct=round(mean(absolute), 5),
            )


def confirmed(path):
    checks = {}
    with path.open() as f:
        for line in f:
            r = json.loads(line)
            key = tuple(r["cmd"])
            if key in checks or r["n"] != 2000 or r["seed"] != 191009:
                raise ValueError("unexpected confirmation")
            checks[key] = r
    return checks


def upgrades(out):
    checks = confirmed(out / "enchanted.jsonl")
    base = checks[()]["dps"]
    rows = json.loads((out / "upgrades.json").read_bytes())
    if set(checks) != {()} | {tuple(r["commands"]) for r in rows}:
        raise ValueError("upgrade coverage mismatch")
    for r in rows:
        result = checks[tuple(r["commands"])]
        slot, key, auction, price, item = r["parts"][0]
        q = r.get("consumable", {})
        yield dict(
            realm=r["realm"],
            slot=slot,
            item=item,
            auction=auction,
            host_copper=price,
            kind=r["kind"],
            upgrade=q.get("itemId", ""),
            simulation_id=q.get("simulationId", ""),
            total_copper=r["cost"],
            ilevel=result["levels"][0],
            dps=round(result["dps"], 2),
            se=round(result["se"], 2),
            gain_pp=round(100 * (result["dps"] / base - 1), 5),
        )


def decisions(out):
    checks = confirmed(out / "confirm.jsonl")
    batches = {
        m: results(out / path)
        for m, path in dict(
            rust="hybrid", fast="fast-check", simc="reference", expanded="expanded"
        ).items()
    }
    base = checks[()]["dps"]
    data = {k: (r["dps"], base, r["se"]) for k, r in checks.items()}
    for realm, groups in contenders(out):
        all_singles = [
            r for rows in groups.values() for r in rows if r["kind"] == "single"
        ]
        pool = shortlist(all_singles, data)[0]
        all_leader = shortlist([r for rows in groups.values() for r in rows], data)[0]
        for mode, rows in groups.items():
            best = shortlist(rows, data)[0]
            key = tuple(best["commands"])
            actual = checks[key]
            leader = all_leader if mode == "expanded" else pool
            win = checks[tuple(leader["commands"])]["dps"]
            ref = groups["simc"]
            simc = shortlist(ref, data)[0]
            timed = shortlist(rows, batches[mode])[0]
            reference = shortlist(ref, batches["simc"])[0]

            def decision(r, batch):
                a, b, _ = batch[tuple(r["commands"])]
                return r["commands"] if a > b else []

            yield dict(
                realm=realm,
                batch_contains=int(
                    any(r["commands"] == reference["commands"] for r in rows)
                ),
                batch_decision=int(
                    decision(timed, batches[mode])
                    == decision(reference, batches["simc"])
                ),
                batch_same_item=int(timed["commands"] == reference["commands"]),
                method=mode,
                slots="+".join(p[0] for p in best["parts"]),
                ids="+".join(str(p[-1]) for p in best["parts"]),
                ilevel="+".join(map(str, actual["levels"])),
                upgrade=best.get("consumable", {}).get("itemId", ""),
                cost_copper=best["cost"],
                auction="+".join(str(p[2]) for p in best["parts"]),
                base=round(base, 2),
                best_dps=round(actual["dps"], 2),
                se=round(actual["se"], 2),
                gain_pp=round(100 * (actual["dps"] / base - 1), 5),
                same_as_screen_final=int(best["commands"] == simc["commands"]),
                includes_screen_final=int(
                    any(r["commands"] == simc["commands"] for r in rows)
                ),
                contains_pool_best=int(actual["dps"] == win),
                loss_pp=round(
                    100 * (max(win, base) - max(actual["dps"], base)) / base, 5
                ),
                above_owned_levels=int(max(actual["levels"]) > 344),
            )


if __name__ == "__main__":
    out = Path(sys.argv[1])
    write(out / "slots.csv", list(error_rows(out)))
    write(out / "decisions.csv", list(decisions(out)))
    write(out / "upgrades.csv", list(upgrades(out)))
