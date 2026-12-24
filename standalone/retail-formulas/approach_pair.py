"""One fixed-budget holdout for the unresolved MID2 24-yard pair."""

from pathlib import Path
import json
import sys
import gem_grid as g
from retail_search.final import verify, Sample
from retail_search.quality import finalist_losses

KEYS = [0, 24]
BUDGET = (40000,)
SEED = 40000000
OUT = Path("approach_MID2_pair.json")


def sample(i, n, seed):
    gem, *hands = g.rows("MID2")[i]
    b = g.PROFILES["MID2"]
    return b.sample(b.ROWS.index(tuple(hands)), n, seed, gem=gem, approach=True)


if __name__ == "__main__":
    samples = json.loads(Path("approach_MID2_ties.json").read_text())["samples"]
    bounds = finalist_losses(
        {
            int(k): Sample.from_simc(v["n"], v["dps"], v["se"])
            for k, v in samples.items()
        }
    )
    if sorted(k for k, v in bounds.items() if not v.lower) != KEYS:
        raise ValueError("Unexpected pair")
    if len(sys.argv) > 1:
        result = verify(KEYS, sample, BUDGET, SEED, split=True)
        OUT.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    data = json.loads(OUT.read_text())
    if data["shortlist"] != KEYS:
        raise ValueError("Pair mismatch")
    g.audit(data, BUDGET, SEED, split=True)
    print(data["remaining"], data["scores"], data["seconds"])
