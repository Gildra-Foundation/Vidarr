"""Replay physical purchases and record SimC model caveats separately from sampling error."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import resource
import sys
from time import perf_counter
from .depth import scenario, SEEDS
from .mixed import ROOT, WORKERS
from .simc_live import simulate_report, check_report


def read(name):
    source = (ROOT / f"depth_{name}.json").read_bytes()
    final = (ROOT / f"depth_{name}_confirm.json").read_bytes()
    report = json.loads(final)
    if report["sourceSha256"] != sha256(source).hexdigest():
        raise ValueError("Inconsistent source reports")
    data = json.loads(source)
    jobs = [dict(i=i, **row["screen"]) for i, row in enumerate(data["rows"])]
    return data, jobs + report["runs"], sha256(source + final).hexdigest()


def replay(binary, profiles, name):
    profile, seed, domain = scenario(profiles, name)
    data, jobs, digest = read(name)
    if domain["sha256"] != data["sha256"] or domain["market"] != data["market"]:
        raise ValueError("Profile or market changed")
    for row, expected in zip(data["rows"], domain["rows"], strict=True):
        if any(row[k] != v for k, v in expected.items()):
            raise ValueError("Purchase changed")

    def verify(job):
        i, n = job["i"], job["n"]
        gear = domain["rows"][i]["gear"]
        stream = seed + 1000 * n + i
        report = simulate_report(binary, profile, gear, n, stream)
        score = check_report(report, domain["spec"], gear, n, stream, 120)
        if dict(i=i, **score) != job:
            raise ValueError(f"Unexpected score {name} {i} {n}")
        warnings = sorted(
            set(
                (w["level"], w["message"])
                for w in report.get("logs", [])
                if w["level"] != "trivial"
            )
        )
        return [i, n, warnings]

    start = perf_counter()
    catalog = []
    rows = []
    with ThreadPoolExecutor(WORKERS) as pool:
        for i, n, warnings in pool.map(verify, jobs):
            for warning in warnings:
                if warning not in catalog:
                    catalog.append(warning)
            rows.append([i, n, [catalog.index(w) for w in warnings]])
    return dict(
        source=digest,
        seconds=perf_counter() - start,
        max_child_rss_kib=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
        workers=WORKERS,
        catalog=catalog,
        rows=rows,
    )


if __name__ == "__main__":
    binary, profiles, out = [Path(p).resolve() for p in sys.argv[1:4]]
    for name in sys.argv[4:] or SEEDS:
        report = replay(binary, profiles, name)
        (out / f"warnings_{name}.json").write_text(
            json.dumps(report, allow_nan=False) + "\n"
        )
        print(
            name,
            len(report["rows"]),
            len(report["catalog"]),
            report["seconds"],
            flush=True,
        )
