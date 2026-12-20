"""Private replay tools. Never use retrospective matches as production certificates."""
import json
import math
import resource
import statistics
import time
from pathlib import Path


def prefix(small, large):
    return bool(small) and small == large[:len(small)]


def audit(rows):
    seen = {}
    saved = hits = 0
    for key, n, samples in rows:
        if len(samples) != n:
            raise ValueError("partial response")
        if key in seen:
            if samples != seen[key]:
                raise ValueError("state conflict")
            hits += 1
            saved += n
        seen[key] = samples
    return hits, saved


def bench(label, callback):
    data = [[], []]
    results = [None, None]
    for i in range(5):
        for side in (i % 2, 1-i % 2):
            start = time.monotonic_ns(), time.process_time_ns()
            result = callback(side)
            elapsed = time.monotonic_ns()-start[0], time.process_time_ns()-start[1]
            data[side].append(elapsed)
            if results[side] is not None and results[side] != result:
                raise ValueError("non-deterministic")
            results[side] = result
    def stats(x):
        return [round(f(x)/1e6, 4) for f in (statistics.median, min, max)]
    print(json.dumps(dict(label=label, results=results, rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                          ms=[[stats(x) for x in zip(*side)] for side in data])))


def key(value):
    return json.dumps(value, separators=(",", ":"), sort_keys=True, allow_nan=False)


def retail(file):
    rows = json.loads(file.read_bytes())
    for i, row in enumerate(rows):
        samples = []
        trace = file.with_name(f"tr-{file.name[2:]}-{i}")
        for line in trace.read_text().splitlines():
            name, idx, seed, count, value = line.split()
            if name != "base" or int(idx) != len(samples) or idx != count:
                raise ValueError("sequence")
            samples.append((int(seed), float.fromhex(value)))
        score = row["score"]
        if len(samples) != score["iterations"]:
            raise ValueError("incomplete")
        row["trace"] = samples
    return rows


def summary(samples):
    # SimC sample_data.hpp, population variance and one unscored warm-up.
    values = [x for _, x in samples[1:]]
    n = len(values)
    total = 0.
    for x in values:
        total += x
    mean = total/n
    variance = 0.
    for x in values:
        variance += (x-mean)*(x-mean)
    return mean, math.sqrt(variance/n/n)


def reuse(rows, active):
    # This oracle sees all future requests, including rejected quick screens.
    # It gives an upper limit, not a way to know in advance who will qualify.
    seen = {}
    hits = fights = saved = conflicts = 0
    for row in reversed(rows):
        samples = row["trace"]
        n = len(samples)
        fights += n
        if active:
            body = dict(row["body"])
            del body["precision"]
            k = key([row["score"]["engine"], body])
            other = seen.get(k, [])
            if prefix(samples, other):
                score = row["score"]
                if summary(other[:n]) == (score["dps"], score["dpsError"]):
                    hits += 1
                    saved += n
                else:
                    conflicts += 1
            if len(other) < n:
                seen[k] = samples
    return [len(rows)-hits, fights-saved, conflicts]


def forever(file):
    batches = json.loads(file.read_bytes().splitlines()[1])
    # Battles.measure concatenates the two halves of the last answer in place.
    for stage, batch, results in batches:
        if stage != "equipment" and len(batch) == len(results)+1:
            a, b = [v["simOptions"] for v in batch[-2:]]
            n = a["iterations"]
            if int(b["randomSeed"]) != int(a["randomSeed"])+n or n+b["iterations"] != len(results[-1]):
                raise ValueError("invalid split")
            results[-1:] = [results[-1][:n], results[-1][n:]]
    return [(stage, req, scores) for stage, batch, results in batches if stage != "equipment"
            for req, scores in zip(batch, results, strict=True)]


def actor(req):
    return req["raid"]["parties"][0]["players"][0]


def states(file, rows, export):
    raw = file.with_suffix(".items")
    items = [actor(req)["equipment"]["items"] for _, req, _ in rows]
    if export:
        raw.write_text(key(items))
        return
    if key(items) != raw.read_text():
        raise ValueError("stale inventory")
    states = json.loads(raw.with_suffix(".items.states").read_bytes())
    if len(states) != len(rows):
        raise ValueError("missing row")
    return states


def project(rows, projections, active):
    stream = []
    for (_, req, scores), state in zip(rows, projections, strict=True):
        equipment = actor(req)["equipment"]
        old = equipment["items"]
        try:
            if active:
                equipment["items"] = state
            stream.append((key(req), req["simOptions"]["iterations"], scores))
        finally:
            equipment["items"] = old
    hits, saved = audit(stream)
    return [len(rows)-hits, sum(len(v) for _, _, v in rows)-saved]


if __name__ == "__main__":
    import sys
    for arg in sys.argv[1:]:
        file = Path(arg)
        if file.name.startswith("r-"):
            rows = retail(file)
            bench(file.name, lambda active: reuse(rows, active))
        else:
            rows = forever(file)
            prepared = states(file, rows, not file.with_suffix(".items.states").exists())
            if prepared:
                bench(file.name, lambda active: project(rows, prepared, active))
