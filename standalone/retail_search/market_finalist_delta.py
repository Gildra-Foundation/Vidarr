"""Compare verified shortlists on the same battles, including keeping owned gear."""

import argparse
import csv
from pathlib import Path
from .market_finalists import plans
from .market_thresholds import cached


def decision(base, tokens, rows, score):
    if not tokens or len(tokens) != len(rows):
        raise ValueError("incomplete finalist list")
    choices = [(score(base), 0, base, 0)]
    choices.extend(
        (score(token), row["total"], token, i)
        for i, (token, row) in enumerate(zip(tokens, rows, strict=True), 1)
    )
    return min(choices, key=lambda x: (-x[0], x[1], x[3]))


def compare(folder, actors, cache, first, second, output):
    _, left, a = plans(folder, actors, first)
    _, right, b = plans(folder, actors, second)
    if left.keys() != right.keys():
        raise ValueError("different coverage")

    def score(token):
        return cached(cache / (token + ".json"), token)

    rows = []
    for key in sorted(left):
        base, old = left[key]
        ref, new = right[key]
        if base != ref:
            raise ValueError("different reference")
        x, cost_x, id_x, i = decision(base, old, a[key], score)
        y, cost_y, id_y, j = decision(base, new, b[key], score)
        rows.append(
            [
                *key,
                score(base),
                i,
                j,
                cost_x,
                cost_y,
                x,
                y,
                100 * (y - x) / score(base),
                int(id_x != id_y),
                len(set(old) & set(new)),
            ]
        )
    with output.open("w") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(
            "profile realm base original_rank revised_rank original_copper revised_copper original_dps revised_dps delta_pp changed_job shared_jobs".split()
        )
        writer.writerows(rows)
    print(
        "groups",
        len(rows),
        "changed",
        sum(r[-2] for r in rows),
        "better",
        sum(r[-3] > 0 for r in rows),
        "worse",
        sum(r[-3] < 0 for r in rows),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arg in ("folder", "actors", "cache", "first", "second", "output"):
        p.add_argument(arg, type=lambda s: Path(s).resolve())
    compare(**vars(p.parse_args()))
