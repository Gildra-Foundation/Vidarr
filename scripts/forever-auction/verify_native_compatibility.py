"""Reproduce the unchanged nine-spec baseline after a native binary update."""
import argparse
import json
from pathlib import Path

from auctions import equipment, with_gear
from calibrate import digest, preset, Scorer
from market_jobs import demos
from verify_dev_gear import require


def measure(old, new, output):
    report = {}
    with Scorer(old) as a, Scorer(new) as b:
        for spec in sorted(demos()):
            engine, profile = preset(old/"data", spec)
            require((engine, profile) == preset(new/"data", spec), "Different baseline preset")
            gear = equipment(engine, profile)
            profile.update(iterations=750, duration=120, seed=3241701)
            trial = with_gear(engine, profile, gear)
            before = a.score(engine, trial)
            after = b.score(engine, trial)
            require(before == after and len(before["scores"]) == 750, "Native baseline regression")
            report[spec] = dict(before=digest(before), after=digest(after), trial=digest(trial))
            print(spec, flush=True)
    require(len(report) == 9, "Missing class")
    output.write_text(json.dumps(report, indent=2)+"\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("old", "new", "output"):
        parser.add_argument("--"+name, type=Path, required=True)
    measure(**vars(parser.parse_args()))
