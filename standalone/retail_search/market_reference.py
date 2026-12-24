"""Re-score the entire saved equipment domain with fresh SimC streams."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import resource
import sys
from time import perf_counter

from .ring_lots import ROOT
from .ring_oracle import check_screen, check_upgrades
from .simc_live import MANIFEST, measure

SAMPLES = 1500
WORKERS = 4
CASES = {"frost": 510000000, "fury": 520000000}


def load_case(name):
    raw = (ROOT / f"ring_{name}_joint.json").read_bytes()
    data = json.loads(raw)
    market = json.loads((ROOT / "ring_lots.json").read_bytes())
    rows = data["screen"]
    bare = [r for r in rows if "enhancement" not in r["receipt"]["result"]]
    check_screen(market, data["catalog"], bare, data["assembly"])
    check_upgrades(data["regional"], data["catalog"], rows)
    return data, sha256(raw).hexdigest()


def run(binary, profiles, name):
    data, digest = load_case(name)
    profile = profiles / data["profile"]
    if sha256(profile.read_bytes()).hexdigest() != data["sha256"]:
        raise ValueError("Different profile")
    seed = CASES[name]
    rows = data["screen"]

    def sample(index):
        return measure(
            binary, profile, data["spec"], rows[index]["gear"], SAMPLES, seed + index
        )

    started = perf_counter()
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        scores = list(pool.map(sample, range(len(rows))))
    return dict(
        name=name,
        source_sha256=digest,
        profile_sha256=data["sha256"],
        build=MANIFEST["build"],
        revision=MANIFEST["revision"],
        workers=WORKERS,
        seconds=perf_counter() - started,
        max_child_rss_kib=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
        scores=scores,
    )


if __name__ == "__main__":
    binary, profiles, name, output = sys.argv[1:]
    result = run(Path(binary), Path(profiles), name)
    Path(output).write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    print(name, len(result["scores"]), result["seconds"])
