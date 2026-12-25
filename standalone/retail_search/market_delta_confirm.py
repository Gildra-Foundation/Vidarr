"""Recheck frozen shortlist decisions with independent battles."""

import argparse
import csv
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from .market_effects import digest
from .market_finalists import plans
from .market_set_combat import measure
from .market_thresholds import BUILD


def confirm(
    binary, folder, actors, first, second, delta, output, changed=False, seed=99283
):
    if digest(binary) != BUILD:
        raise ValueError("unexpected SimC binary")
    a, l, _ = plans(folder, actors, first)
    b, r, _ = plans(folder, actors, second)
    with delta.open() as f:
        rows = sorted(csv.DictReader(f), key=lambda x: float(x["delta_pp"]))
    if (
        len(rows) != 182
        or l.keys() != r.keys()
        or {(x["profile"], int(x["realm"])) for x in rows} != l.keys()
    ):
        raise ValueError("incomplete comparison")

    def score(job):
        return measure(binary, actors, job, iterations=2000, seed=seed)

    with ThreadPoolExecutor(max_workers=2) as pool, output.open("w") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(
            "profile realm first_delta_pp repeat_base original_choice revised_choice repeat_delta_pp".split()
        )
        selected = (
            [r for r in rows if r["changed_job"] == "1"]
            if changed
            else [rows[0], rows[-1], rows[-2]]
        )
        for row in selected:
            key = row["profile"], int(row["realm"])
            base, x = l[key]
            ref, y = r[key]
            if base != ref:
                raise ValueError("different actors")
            old = [base, *x][int(row["original_rank"])]
            new = [ref, *y][int(row["revised_rank"])]
            if changed and old == new:
                raise ValueError("unchanged job")
            jobs = {base: a[base], old: a[old], new: b[new]}
            result = dict(zip(jobs, pool.map(score, jobs.values()), strict=True))
            d, p, q = result[base], result[old], result[new]
            writer.writerow(
                [*key, row["delta_pp"], d, p, q, 100 * (max(d, q) - max(d, p)) / d]
            )
            f.flush()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arg in ("binary", "folder", "actors", "first", "second", "delta", "output"):
        p.add_argument(arg, type=lambda s: Path(s).resolve())
    p.add_argument("--changed", action="store_true")
    p.add_argument("--seed", type=int, default=99283)
    confirm(**vars(p.parse_args()))
