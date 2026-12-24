"""Matched trial budgets on the stock eight-bow search, with real SimC finals."""

import json
from pathlib import Path
import marks_consumables as c
from marks_consumables import m, w, z

OUTPUT = Path("tests/marks_mid2_consumable_budget.json")
REFERENCE = 359000000
SEEDS = (360000000, 361000000, 362000000)
TRIALS = (6000, 1200, 400)


def run(sim, cache, seed, n):
    return z.search(
        range(c.WIDTH),
        None if not n else lambda keys: c.score(cache, keys, n, seed - 1),
        lambda k, count, s: c.sample(sim, cache, k, count, s),
        seed=seed,
        budgets=z.BUDGETS,
        reference_n=3000,
        workers=4,
    )


def capture(sim, cache):
    data = dict(
        cache=cache,
        effects=c.load(),
        reference=run(sim, cache, REFERENCE, 0),
        models={},
    )
    for i, seed in enumerate(SEEDS):
        for n in TRIALS[i:] + TRIALS[:i]:
            row = run(sim, cache, seed, n)
            data["models"][f"{seed}-{n}"] = row
            print(seed, n, row["total_seconds"], row["final"]["shortlist"], flush=True)
    OUTPUT.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")


def summarize(data):
    from statistics import mean

    ref = data["reference"]
    control = json.loads(c.REFERENCE.read_text())[3:]
    print(
        "Reference",
        ref["total_seconds"],
        ref["final"]["shortlist"],
        ref["final"]["winner"],
    )
    for n in TRIALS:
        for seed in SEEDS:
            run = data["models"][f"{seed}-{n}"]

            def indexed(r):
                return dict(r, scores={int(k): v for k, v in r["scores"].items()})

            q = z.measure(indexed(run), indexed(ref), 0)
            scores = list(run["scores"].values())
            errors = [
                100 * (x["dps"] / y["dps"] - 1)
                for x, y in zip(scores, control, strict=True)
            ]
            gain = mean(
                abs(100 * (x["dps"] / scores[0]["dps"] - y["dps"] / control[0]["dps"]))
                for x, y in zip(scores[1:], control[1:], strict=True)
            )
            print(
                n,
                seed,
                run["final"]["winner"],
                *(
                    round(v, 4)
                    for v in [
                        run["screen_seconds"],
                        run["total_seconds"],
                        q.speedup,
                        q.baseline_error_pct,
                        q.swaps_pct.maximum,
                        q.gain_pp.mean,
                        max(map(abs, errors)),
                        gain,
                    ]
                ),
            )


def replay(data, cache):
    if (
        data["cache"] != cache
        or data["effects"] != c.load()
        or set(data["models"]) != {f"{s}-{n}" for s in SEEDS for n in TRIALS}
    ):
        raise ValueError("Unexpected consumable search")
    for k, row in data["reference"]["scores"].items():
        c.validate_stats(cache, row, int(k), 4)
    for n in TRIALS:
        for seed in SEEDS:
            run = data["models"][f"{seed}-{n}"]
            z.audit_search(
                dict(reference=data["reference"], model=run),
                range(c.WIDTH),
                dict(reference=REFERENCE, model=seed),
                lambda k: w.BOWS[k],
                lambda keys, count, s: c.score(cache, keys, count, s),
                trials=n,
            )
    summarize(data)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--sim")
    args = parser.parse_args()
    cache = m.load()
    if args.sim:
        capture(args.sim, cache)
    replay(json.loads(OUTPUT.read_text()), cache)
