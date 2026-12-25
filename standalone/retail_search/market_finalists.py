"""Fresh SimC confirmation of the frozen Rust top five, with the original gear outside the five."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
import csv
import json
from pathlib import Path
from .legacy_effect import cases
from .market_effects import digest
from .market_set_combat import measure
from .market_thresholds import BUILD, cached, job_for, proof, receipts

OPTIONS = dict(seed=76123, iterations=750)


def plans(folder, actors, selected):
    groups = {}
    requests = {}
    pending = set()
    for line in selected.read_text().splitlines():
        group = json.loads(line)
        name, realm = key = group["name"], group["realm"]
        region, spec = name.split(".")
        rows = group["proposals"]
        if (
            key in groups
            or not group["includeBaseline"]
            or not group["requiresFullSimulation"]
            or not 1 <= len(rows) <= 5
        ):
            raise ValueError("unverified shortlist")
        groups[key] = rows
        for row in rows:
            token = json.dumps(row, sort_keys=True)
            if (row["name"], row["realm"]) != key or token in pending:
                raise ValueError("duplicate or misrouted candidate")
            pending.add(token)
            for _, item, k, *_ in row["purchases"]:
                requests[region, spec, k] = dict(
                    spec=spec, snapshot=region, key=k, itemId=item
                )
    counts = Counter()
    for key, row in receipts(folder / "native.candidates.jsonl"):
        counts[key[:2]] += 1
        pending.discard(json.dumps(row, sort_keys=True))
    if (
        pending
        or len(counts) != 182
        or set(counts) != set(groups)
        or any(len(groups[k]) != min(5, n) for k, n in counts.items())
    ):
        raise ValueError("missing shortlist or native evidence")
    by_slot = {
        (c["spec"], c["key"], c["slot"]): c for c in cases(actors, requests.values())
    }
    jobs = {}
    links = {}

    def add(job):
        token = proof(dict(job, **OPTIONS))
        jobs[token] = job
        return token

    for key, rows in groups.items():
        changes = [job_for(by_slot, row, row["purchases"]) for row in rows]
        baseline = add(dict(changes[0], changes=[], expected=[]))
        links[key] = baseline, [add(job) for job in changes]
    return jobs, links, groups


def run(binary, folder, actors, selected, output, report, workers):
    if digest(binary) != BUILD:
        raise ValueError("expected M51")
    jobs, links, groups = plans(folder, actors, selected)
    print("jobs", len(jobs))
    output.mkdir(exist_ok=True)

    def score(token):
        path = output / (token + ".json")
        if not path.exists():
            dps = measure(binary, actors, jobs[token], **OPTIONS)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(dict(proof=token, dps=dps)))
            tmp.replace(path)
        return cached(path, token)

    scores = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        tasks = {pool.submit(score, k): k for k in jobs}
        try:
            for n, f in enumerate(as_completed(tasks), 1):
                scores[tasks[f]] = f.result()
                if n % 25 == 0 or n == len(tasks):
                    print(n)
        except BaseException:
            for f in tasks:
                f.cancel()
            raise
    with report.open("w") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(
            "profile realm candidates base best_candidate gain_pp rank copper model_warning".split()
        )
        for key, (baseline, rows) in sorted(links.items()):
            base = scores[baseline]
            i = min(
                range(len(rows)),
                key=lambda i: (-scores[rows[i]], groups[key][i]["total"], i),
            )
            best = scores[rows[i]]
            writer.writerow(
                [
                    *key,
                    len(rows),
                    base,
                    best,
                    100 * (best / base - 1),
                    i + 1,
                    groups[key][i]["total"],
                    groups[key][i]["modelWarning"],
                ]
            )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arg in ("binary", "folder", "actors", "selected", "output", "report"):
        p.add_argument(arg, type=lambda s: Path(s).resolve())
    p.add_argument("--workers", type=int, default=2)
    run(**vars(p.parse_args()))
