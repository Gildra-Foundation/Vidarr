"""Independent native screen of every bare slot placement on the archive."""

import argparse
from pathlib import Path
from time import perf_counter
from .fury90_inputs import markets, placements
from .fury90_screen import screen


def run(root, out, workers):
    start = perf_counter()
    keys = {}
    for market in markets(root):
        for row in market["candidates"]:
            for _, cmd in placements(row):
                old = keys.setdefault((cmd,), row["level"])
                if old != row["level"]:
                    raise ValueError("level alias")
    print(len(keys), flush=True)
    scores = screen(root, out, keys, 20, 207121, workers)
    if any(scores[k]["levels"] != [v] for k, v in keys.items()):
        raise ValueError("screen level mismatch")
    print(len(scores), perf_counter() - start)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("workers", type=int)
    run(**vars(p.parse_args()))
