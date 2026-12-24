"""Replay the Rust calculation and both recorded top-five elimination paths."""

import json
from pathlib import Path
from weapon_batch import ROWS, predict
from retail_search.audit import audit
from retail_search.quality import measure


def replay(mode):
    result = json.loads(Path(f"weapon_{mode}.json").read_text())
    if list(map(tuple, result["rows"])) != ROWS:
        raise ValueError("Unexpected search space")
    hybrid = mode == "hybrid"
    seed = 11000000 if hybrid else 12000000
    scores = {int(k): v for k, v in result["scores"].items()}
    if list(scores) != list(range(len(ROWS))) or any(
        (row["n"], row["seed"]) != ((1600, 7700783) if hybrid else (3000, seed + i))
        for i, row in scores.items()
    ):
        raise ValueError("Screen samples")
    if hybrid and list(scores.values()) != predict(scores):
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
    print(measure(replay("hybrid"), replay("reference"), ROWS.index((8041, 7983, 0))))
