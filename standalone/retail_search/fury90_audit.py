"""Long independent check of leaders, apparent bare gains, depth and slot controls."""

import argparse
from collections import defaultdict
from pathlib import Path
import json
from hashlib import sha256
from time import perf_counter

from .fury90_combat import control, line
from .fury90_picker import collect, emit, ratios
from .fury90_screen import confirm
from .fury_rank import score

N = 2000
SEED = 301901
OFFERS = "485b932eb642a5e96a858d9f2f28662b8a11b46094fe9ac73eee9e554ab6f4fd"


def read_scores(path):
    with path.open() as f:
        rows = {}
        for d in map(json.loads, f):
            k = tuple(d.pop("commands"))
            if k in rows or min(d["dps"], d["base"]) <= 0:
                raise ValueError("duplicate or invalid score")
            rows[k] = d
    return rows


def reference(folder):
    if (folder / "reference/screen").exists():
        return read_scores(folder / "reference/screen/scores.jsonl")
    a = read_scores(folder / "bare/scores.jsonl")
    b = read_scores(folder / "reference/extra/scores.jsonl")
    if a[()] != b[()] or a.keys() & b.keys() != {()}:
        raise ValueError("inconsistent native screen")
    return a | b


def labels(folder, jobs):
    samples = defaultdict(set)
    initial = reference(folder)
    first = ratios(jobs, initial)
    if any(v["n"] != 20 for v in initial.values()):
        raise ValueError("unexpected screen depth")
    checks = defaultdict(list)
    for k, p in jobs.items():
        n = len(p.picks)
        if p.enhancements:
            if not n and len(p.enhancements.parts) > 1:
                samples[k].add("bundle")
            elif n and first[k] > 1:
                samples[k].add("mixed_gain")
        else:
            if first[k] > 1:
                samples[k].add("bare_gain" if n == 1 else "pair_gain")
            group = p.picks[0].slot if n == 1 else str(n)
            checks[group].append((-sum(v.level for v in p.picks), k))
    # Deterministic out-of-leader controls independent of either DPS ranking.
    for group, rows in checks.items():
        samples[min(rows)[1]].add("control_" + group)
    for mode in ("hybrid", "reference"):
        if sha256((folder / mode / "offers.jsonl").read_bytes()).hexdigest() != OFFERS:
            raise ValueError("different candidate pool")
        for k in read_scores(folder / mode / "final/scores.jsonl"):
            if k:
                samples[k].add(mode)
    return {k: sorted(v) for k, v in sorted(samples.items())}


def run(root, folder, out, exe, workers):
    t = perf_counter()
    out.mkdir(parents=True)
    _, jobs = collect(root, out)
    if sha256((out / "offers.jsonl").read_bytes()).hexdigest() != OFFERS:
        raise ValueError("unexpected receipt pool")
    checked = labels(folder, jobs)
    (out / "selection.jsonl").write_text(
        "".join(
            json.dumps(dict(commands=k, labels=v)) + "\n" for k, v in checked.items()
        )
    )
    print("holdout", len(checked), perf_counter() - t, flush=True)
    native = confirm(root, out / "long", checked, N, SEED, workers)
    ratios({k: jobs[k] for k in checked}, native)
    print("native", perf_counter() - t, flush=True)
    actor, owned = control()
    path = out / "actor.simc"
    path.write_text(actor)
    inputs = {(): line(owned, {})}
    for key in checked:
        row = jobs[key].inputs(owned)
        if row:
            inputs[key] = row
    values = score(
        exe,
        path,
        inputs.values(),
        N,
        workers,
        bloodlust=True,
        raid="combined,skyfury",
        provisions=True,
    )
    with (out / "rust.jsonl").open("x") as f:
        for key, dps in zip(inputs, values, strict=True):
            emit(f, dict(commands=key, dps=dps, base=values[0], n=N))
    print("done", len(inputs) - 1, perf_counter() - t, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "folder", "out", "exe"):
        p.add_argument(name, type=Path)
    p.add_argument("--workers", type=int, default=6)
    run(**vars(p.parse_args()))
