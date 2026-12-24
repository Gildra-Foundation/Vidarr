"""Independent common-random-number comparison. Never feed reference scores into selection."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import resource
import sys
from time import perf_counter
from .depth import scenario
from .mixed import ROOT, WORKERS, evaluate


def run(binary, profiles, name):
    profile, base, expected = scenario(profiles, name)
    raw = (ROOT / f"depth_{name}.json").read_bytes()
    data = json.loads(raw)
    if any(
        data[k] != expected[k]
        for k in ("sha256", "market", "spec", "revision", "build")
    ) or [r["gear"] for r in data["rows"]] != [r["gear"] for r in expected["rows"]]:
        raise ValueError("Fixture mismatch")

    def sample(row):
        return evaluate(
            binary, profile, data["spec"], row["gear"], 100, base + 3000000
        )[0]

    start = perf_counter()
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        scores = list(pool.map(sample, expected["rows"]))
    return dict(
        sourceSha256=sha256(raw).hexdigest(),
        workers=WORKERS,
        seconds=perf_counter() - start,
        max_child_rss_kib=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
        scores=scores,
    )


if __name__ == "__main__":
    binary, profiles, out = map(lambda p: Path(p).resolve(), sys.argv[1:4])
    for name in sys.argv[4:] or ["hunter"]:
        report = run(binary, profiles, name)
        (out / f"depth_{name}_paired.json").write_text(
            json.dumps(report, indent=2, allow_nan=False) + "\n"
        )
        print(name, report["seconds"])
