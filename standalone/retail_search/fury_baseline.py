"""Separate raid and consumable contributions from the unbuffed Fury diagnostic."""

import json
from pathlib import Path
import sys
from .legacy_effect import simulate
from .market_thresholds import BUILD, digest
from .fury_rank import build, retained, score, profile


def measure(root, out, exe):
    actor = out / "actor.simc"
    actor.write_text(profile())
    encode = build(root / "m60/coated.txt", root / "m56/answers.txt")
    lines = [retained(encode([]), [])]
    print("rust", score(exe, actor, lines, 2000, 1), flush=True)
    spec = "fury-warrior"
    binary = root / "m51/simc/engine/simc"
    if digest(binary) != BUILD:
        raise ValueError("unexpected binary")
    actors = root / "m52/actors"
    args = json.loads((actors / spec / "plans.json").read_bytes())["args"]
    args = [
        {
            "deterministic=1": "deterministic=0",
            "report_details=0": "report_details=1",
        }.get(a, a)
        for a in args
    ]
    case = dict(spec=spec, changes=[], args=args)
    for mode in ("native", "no-raid", "no-raid-no-food-flask-potion-augment"):
        if mode == "no-raid":
            args.append("optimal_raid=0")
        elif mode != "native":
            args.extend(
                [
                    "food=disabled",
                    "flask=disabled",
                    "potion=disabled",
                    "augmentation=disabled",
                ]
            )
        a = simulate(binary, actors, case, iterations=2000, seed=191009)
        d = a["collected_data"]["dps"]
        print(mode, d["mean"], d["mean_std_dev"], flush=True)


if __name__ == "__main__":
    measure(*(Path(p).resolve() for p in sys.argv[1:]))
