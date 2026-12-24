"""Replay the Rust calculation and both recorded top-five elimination paths."""

import json
import sys
from pathlib import Path
from weapon_batch import ROWS, predict
from retail_search.audit import audit
from retail_search.quality import measure


def replay(mode, full=False):
    prefix = "full" if full else "weapon"
    result = json.loads(Path(f"{prefix}_{mode}.json").read_text())
    if list(map(tuple, result["rows"])) != ROWS:
        raise ValueError("Unexpected search space")
    hybrid = mode == "hybrid"
    seed = (11000000 if hybrid else 12000000) + (4000000 if full else 0)
    model_seed = 7700785 if full else 7700783
    scores = {int(k): v for k, v in result["scores"].items()}
    if list(scores) != list(range(len(ROWS))) or any(
        (row["n"], row["seed"]) != ((1600, model_seed) if hybrid else (3000, seed + i))
        for i, row in scores.items()
    ):
        raise ValueError("Screen samples")
    if hybrid and list(scores.values()) != predict(scores, seed=model_seed, full=full):
        raise ValueError("Changed Rust scores")
    final = result["final"]
    if sorted(scores, key=lambda i: -scores[i]["dps"])[:5] != final["shortlist"]:
        raise ValueError("Shortlist")
    audit(final, (500, 2000, 10000), seed + len(ROWS), split=True)
    result["scores"] = scores
    print(
        mode,
        result["screen_seconds"],
        result["total_seconds"],
        final["shortlist"],
        final["remaining"],
        final["fights"],
    )
    return result


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--full"]):
        raise SystemExit("usage: weapon_report.py [--full]")
    full = "--full" in sys.argv
    print(
        measure(
            replay("hybrid", full),
            replay("reference", full),
            ROWS.index((8041, 7983, 0)),
        )
    )
