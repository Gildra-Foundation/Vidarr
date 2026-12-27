"""One standalone seeded simulation per distinct finalist, independent of batch order."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import re
import time
from .fury_verify import results, shortlist, singletons
from .market_thresholds import BUILD, digest
from .legacy_effect import simulate
from .fury_screen import SQUISH_BUILD


def contenders(out):
    data = results(out / "screen")
    data.update(results(out / "extra"))
    groups = singletons(out / "rank/rank.jsonl")
    fast = singletons(out / "fast/rank.jsonl")
    extra = json.loads((out / "extra.json").read_text())
    for realm, rows in groups.items():
        others = [r for r in extra if r["realm"] == realm]
        if {r["commands"][0] for r in rows} != {r["commands"][0] for r in fast[realm]}:
            raise ValueError("coverage drift")
        yield realm, dict(
            rust=rows[:5],
            fast=fast[realm][:5],
            simc=shortlist(rows, data),
            expanded=shortlist(rows + others, data),
        )


def settings(root):
    actors = root / "m52/actors"
    spec = "fury-warrior"
    args = json.loads((actors / spec / "plans.json").read_bytes())["args"]
    args = [
        {
            "deterministic=1": "deterministic=0",
            "report_details=0": "report_details=1",
        }.get(a, a)
        for a in args
    ]
    return actors, spec, args


def run(
    root,
    out,
    n,
    workers,
    seed,
    *,
    commands=None,
    filename="confirm.jsonl",
    squish=False,
):
    binary = root / ("m69/scoped/engine/simc" if squish else "m51/simc/engine/simc")
    if digest(binary) != (SQUISH_BUILD if squish else BUILD):
        raise ValueError("unexpected binary")
    actors, spec, args = settings(root)
    jobs = {(): None}
    if commands is not None:
        jobs.update(dict.fromkeys(map(tuple, commands)))
    else:
        for _, groups in contenders(out):
            for rows in groups.values():
                for r in rows:
                    jobs[tuple(r["commands"])] = None

    def one(changes):
        case = dict(spec=spec, changes=changes, args=args)
        p = simulate(binary, actors, case, iterations=n, seed=seed)
        levels = []
        for c in changes:
            slot = c.split("=")[0]
            equipped = p["gear"][
                {"wrist": "wrists", "shoulder": "shoulders"}.get(slot, slot)
            ]
            item = int(re.search(",id=([0-9]+)", c)[1])
            if equipped["id"] != item or equipped["unknown_bonus_count"]:
                raise ValueError("unresolved finalist")
            levels.append(equipped["ilevel"])
            for part in c.split(","):
                if part.startswith(("gem_id=", "enchant_id=")) and part not in equipped[
                    "encoded_item"
                ].split(","):
                    raise ValueError("enhancement not equipped")
        d = p["collected_data"]["dps"]
        return dict(
            cmd=changes,
            dps=d["mean"],
            se=d["mean_std_dev"],
            levels=levels,
            n=n,
            seed=seed,
        )

    t = time.monotonic()
    with ThreadPoolExecutor(max_workers=workers) as pool, (out / filename).open(
        "w"
    ) as f:
        for i, r in enumerate(pool.map(one, jobs), 1):
            print(json.dumps(r), file=f, flush=True)
            print(i, len(jobs), round(time.monotonic() - t, 3), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arg in ("root", "out"):
        p.add_argument(arg, type=lambda s: Path(s).resolve())
    p.add_argument("--workers", type=int, default=6)
    p.add_argument("--n", type=int, default=2000)
    p.add_argument("--seed", type=int, default=191009)
    run(**vars(p.parse_args()))
