"""Fresh independent fights for all distinct finalists across the M69/M72 arms."""

import argparse
import json
from pathlib import Path
from .fury_build import Native
from .fury_comparison import verified
from .fury_confirm import run as confirm
from .fury_report import write


def evaluate(arms, checks):
    base = checks[()]["dps"]
    for realm in arms["native"]:
        by_arm = {name: group[realm][:5] for name, group in arms.items()}

        def trial(r):
            return checks[tuple(r["commands"])]

        def rank(r):
            return (-trial(r)["dps"], r["cost"], r["commands"], r["parts"])

        best = min((r for rows in by_arm.values() for r in rows), key=rank)
        for name, rows in by_arm.items():
            winner = min(rows, key=rank)
            selected = trial(winner)
            yield dict(
                realm=realm,
                arm=name,
                slot=winner["parts"][0][0],
                item=winner["parts"][0][4],
                auction=winner["parts"][0][2],
                price=winner["cost"],
                simc_base=round(base, 2),
                dps=round(selected["dps"], 2),
                se=round(selected["se"], 2),
                gain_pp=round(100 * (selected["dps"] / base - 1), 5),
                hit=int(any(r["commands"] == best["commands"] for r in rows)),
                tied_dps=int(selected["dps"] == trial(best)["dps"]),
                loss_pp=round(100 * (trial(best)["dps"] - selected["dps"]) / base, 5),
            )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=lambda s: Path(s).resolve())
    p.add_argument("output", type=Path)
    p.add_argument("--workers", type=int, default=6)
    a = p.parse_args()
    arms = {
        mode: verified(a.root / path)[0]
        for mode, path in (
            ("hybrid", "m69/bench/hybrid"),
            ("native", "m69/bench/native"),
            ("refine", "m72/refine"),
        )
    }
    jobs = [
        r["commands"]
        for groups in arms.values()
        for rows in groups.values()
        for r in rows[:5]
    ]
    out = a.root / "m72"
    confirm(
        a.root, out, 2000, a.workers, 301901, commands=jobs, version=Native.ENCHANTS
    )
    with (out / "confirm.jsonl").open() as f:
        checks = {tuple(r["cmd"]): r for r in map(json.loads, f)}
    if set(checks) != {()} | set(map(tuple, jobs)):
        raise ValueError("unverified finalists")
    write(a.output, list(evaluate(arms, checks)))
