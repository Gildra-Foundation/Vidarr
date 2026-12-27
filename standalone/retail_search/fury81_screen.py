"""SimC-only fallback over the complete bounded subset of legal level-81 purchases."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from time import perf_counter

from .fury81_probe import profile, command
from .fury81_combat import args, run, SEED_SCREEN
from .fury_build import Native

N = 20
PLANS = "d78c5b0e14b3a478c397a10b218fb8fadc92cdd82012374b2994de213a501f08"


def commands(row):
    return tuple(command(x["change"], x["slot"]) for x in row["parts"])


def plans(folder):
    raw = (folder / "plans.jsonl").read_bytes()
    if sha256(raw).hexdigest() != PLANS:
        raise ValueError("unverified receipts")
    return list(map(json.loads, raw.splitlines()))


def batch(binary, jobs, expected):
    header = [*args(N, SEED_SCREEN), "profileset_metric=dps"]
    header[header.index("report_details=1")] = "report_details=0"
    extra = [
        f'profileset."job{i}"+={c}' for i, changes in enumerate(jobs) for c in changes
    ]
    with TemporaryDirectory() as work:
        (Path(work) / "group.simc").write_text(
            profile() + "\n" + "\n".join(header + extra) + "\n"
        )
        result = subprocess.run(
            [binary, "group.simc"],
            cwd=work,
            capture_output=True,
            timeout=240,
            env=dict(os.environ, GILDRA_SIMC_BATCH_SINGLE_INIT="1"),
        )
        if result.returncode:
            raise ValueError(
                f"unverified screen ({result.returncode}): {result.stderr[-200:]!r}"
            )
        report = json.loads((Path(work) / "report.json").read_bytes())
    sim = report["sim"]
    base = sim["players"][0]["collected_data"]["dps"]
    data = {r["name"]: r for r in sim["profilesets"]["results"]}
    if (
        sim["options"]["seed"] != SEED_SCREEN
        or base["count"] != N
        or base["mean"] != expected
        or len(data) != len(jobs)
    ):
        raise ValueError("unexpected baseline or count")
    rows = []
    for i, changes in enumerate(jobs):
        r = data[f"job{i}"]
        if r["iterations"] != N + 1 or not 0 < r["mean"] < float("inf"):
            raise ValueError("invalid score")
        rows.append(
            dict(
                commands=changes,
                n=N,
                seed=SEED_SCREEN,
                base=expected,
                dps=r["mean"],
                se=r["mean_stddev"],
            )
        )
    return rows


def screen(root, folder):
    start = perf_counter()
    binary = Native.ENCHANTS.executable(root)
    Native.ENCHANTS.verify(binary)
    jobs = list(dict.fromkeys(commands(r) for p in plans(folder) for r in p["rows"]))
    baseline = run(binary, [], N, SEED_SCREEN)["dps"]
    pages = [jobs[i : i + 48] for i in range(0, len(jobs), 48)]
    tmp = folder / "screen.tmp"
    with ThreadPoolExecutor(max_workers=2) as pool, tmp.open("w") as f:
        for i, rows in enumerate(
            pool.map(lambda p: batch(binary, p, baseline), pages), 1
        ):
            for row in rows:
                print(json.dumps(row, separators=(",", ":")), file=f)
            f.flush()
            print(i, len(pages), round(perf_counter() - start, 2), flush=True)
    tmp.replace(folder / "screen.jsonl")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=lambda s: Path(s).resolve())
    p.add_argument("folder", type=Path)
    screen(**vars(p.parse_args()))
