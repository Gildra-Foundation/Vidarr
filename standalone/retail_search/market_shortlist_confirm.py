"""Fresh direct simulations of the baseline and both winners for M60 decision misses."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
from pathlib import Path
from .legacy_effect import cases
from .market_effects import digest
from .market_set_combat import measure
from .market_thresholds import audit, cached, job_for, proof, receipts, BUILD
from .market_shortlist import priority


def confirm(binary, folder, actors, cache, report, output):
    if digest(binary) != BUILD:
        raise ValueError("unexpected binary")
    with report.open() as f:
        misses = {
            (r["snapshot"] + "." + r["spec"], int(r["realm"])): []
            for r in csv.DictReader(f)
            if r["with_base"] == "0"
        }
    if len(misses) != 4:
        raise ValueError("unexpected M60 sample")
    minima, requests = audit(folder)
    by_slot = {
        (c["spec"], c["key"], c["slot"]): c for c in cases(actors, requests.values())
    }

    def score(job):
        token = proof(job)
        return cached(cache / (token + ".json"), token)

    with (folder / "scores.txt").open() as f:
        previous = None
        for key, row in receipts(folder / "rust.candidates.jsonl"):
            spec = row["name"].split(".")[1]
            if spec != previous:
                original = float(next(f))
                previous = spec
            estimate = float(next(f)) / original
            if key[:2] in misses and row["total"] == minima[key]:
                job = job_for(by_slot, row, row["purchases"])
                misses[key[:2]].append((row, estimate, score(job), job))

    def rerun(job):
        return measure(binary, actors, job, iterations=2000, seed=88109)

    with ThreadPoolExecutor(max_workers=2) as pool, output.open("w") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(
            "profile realm base original_winner original_finalist repeat_winner repeat_finalist difference_pp".split()
        )
        for key, rows in misses.items():
            ordered = sorted(rows, key=lambda x: priority(x[0], x[1]))
            winner = max(rows, key=lambda x: x[2])
            finalist = max(ordered[:5], key=lambda x: x[2])
            base = dict(winner[3], changes=[], expected=[])
            original = score(base)
            if winner[2] <= max(original, finalist[2]):
                raise ValueError("expected first pass loss")
            # A fresh baseline can also beat both proposed purchases.
            ref, x, y = pool.map(rerun, [base, winner[3], finalist[3]])
            writer.writerow(
                [
                    *key,
                    ref,
                    winner[2],
                    finalist[2],
                    x,
                    y,
                    100 * (max(x, ref) - max(y, ref)) / ref,
                ]
            )
            out.flush()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arg in ("binary", "folder", "actors", "cache", "report", "output"):
        p.add_argument(arg, type=lambda s: Path(s).resolve())
    confirm(**vars(p.parse_args()))
