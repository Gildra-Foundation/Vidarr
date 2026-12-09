"""Measure sampling error separately from the attack power and extra attack effects."""
import argparse
import json
from pathlib import Path
from statistics import mean
import sys

sys.path.insert(0, str(Path(__file__).parent / "forever-auction"))
from auctions import equipment, with_gear
from calibrate import Scorer, paired, preset


def summarize(series):
    off, effect, equipped = series
    return dict(dps=list(map(mean, series)), proc=paired(off, effect, 1),
                ap=paired(effect, equipped, 1), total=paired(off, equipped, 1))


def measure(bundle):
    engine, profile = preset(bundle / "data", "paladin-retribution")
    gear = equipment(engine, profile)
    if gear["trinket1"] != 11815:
        raise ValueError("Different trinket preset")
    rows = []
    pooled = [[], [], []]
    seeds = [6399021, 6401521, 6404021]
    with Scorer(bundle) as scorer:
        for seed in [3241701, *seeds]:
            # Three disjoint batches respect the native limit on simulated seconds.
            n = 2500 if seed in seeds else 750
            profile.update(duration=120, iterations=n, seed=seed)
            off = with_gear(engine, profile, gear | dict(trinket1=0))
            on = with_gear(engine, profile, gear)
            scores = [scorer.score(engine, off),
                      scorer.score(engine, on, dict(slot="trinket1", stat="attackPower", amount=-12)),
                      scorer.score(engine, on)]
            if scores[0]["stats"] != scores[1]["stats"]:
                raise ValueError("Unmatched stat control")
            series = [r["scores"] for r in scores]
            if seed in seeds:
                for bucket, fights in zip(pooled, series, strict=True):
                    bucket.extend(fights)
            rows.append(dict(seed=seed, n=n, **summarize(series)))
    rows.append(dict(seeds=seeds, n=len(pooled[0]), **summarize(pooled)))
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("bundle", type=Path)
    print(json.dumps(measure(parser.parse_args().bundle), indent=2))
