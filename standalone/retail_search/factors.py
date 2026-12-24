"""Measure independent ring, gem and enchant responses before seeing any rankings."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import sys
from time import perf_counter

from .depth import scenario, owned
from .mixed import evaluate, WORKERS


def axes(row):
    params = [
        dict(p.split("=", 1) for p in row["gear"][k].split(",")[1:])
        for k in ("finger1", "finger2")
    ]
    return (
        next(iter(row["purchases"]), None),
        *(
            tuple(int(p.get(field, 0)) for p in params)
            for field in ("gem_id", "enchant_id")
        ),
    )


def design(rows):
    # Replacing finger 1 frees both sockets and scrolls, so this layout
    # spans all legal combinations including empty enhancement slots.
    layouts, gems, enchants = {}, {}, {}
    anchor_g = (owned.GEM, 0)
    anchor_e = (owned.ENCHANT, 0)
    features = list(map(axes, rows))
    for i, (layout, g, e) in enumerate(features):
        if g == anchor_g and e == anchor_e:
            layouts[layout] = i
        if layout == "FINGER_1":
            if e == anchor_e and g != anchor_g[::-1]:
                gems.setdefault(tuple(sorted(g)), i)
            if g == anchor_g and e != anchor_e[::-1]:
                enchants.setdefault(tuple(sorted(e)), i)
    return layouts["FINGER_1"], [
        (layouts[l], gems[tuple(sorted(g))], enchants[tuple(sorted(e))])
        for l, g, e in features
    ]


def fingerprint(data):
    plans = [[r["gear"], r["purchases"]] for r in data["rows"]]
    return sha256(
        json.dumps([data["sha256"], data["revision"], plans], sort_keys=True).encode()
    ).hexdigest()


def measure(binary, profiles, name):
    profile, seed, data = scenario(profiles, name)
    reference, indices = design(data["rows"])
    probes = sorted(set(i for group in indices for i in group))

    def probe(i):
        n = 3000 if i in (0, reference) else 1500
        score, _ = evaluate(
            binary,
            profile,
            data["spec"],
            data["rows"][i]["gear"],
            n,
            seed + 4000000 + i,
        )
        return dict(i=i, **score)

    start = perf_counter()
    with ThreadPoolExecutor(WORKERS) as pool:
        scores = list(pool.map(probe, probes))
    return dict(
        design=fingerprint(data),
        workers=WORKERS,
        seconds=perf_counter() - start,
        probes=scores,
    )


if __name__ == "__main__":
    binary, profiles, out = [Path(p).resolve() for p in sys.argv[1:4]]
    for name in sys.argv[4:]:
        report = measure(binary, profiles, name)
        (out / f"factors_{name}.json").write_text(
            json.dumps(report, indent=2, allow_nan=False) + "\n"
        )
        print(name, len(report["probes"]), report["seconds"], flush=True)
