"""Combine complete roster screens and replay the equipped profiles for SimC caveats."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from .encounters import PRESETS
from .market_probe import gear, load_rings
from .mixed import ROOT
from .simc_live import MANIFEST, simulate_report, check_report
from .starter_probe import DONORS, starter

SEEDS = dict(
    aoe=710000000,
    waves=720000000,
    downtime=730000000,
    movement=740000000,
    single=750000000,
    route=780000000,
)


def sources():
    records = {}
    for tier in ["MID1", "MID2"]:
        data = json.loads((ROOT / f"market_{tier}.json").read_bytes())
        for spec, row in data["results"].items():
            if row["status"] == "measured":
                records[spec] = (row["profile"], row["sha256"])
    return records


def replay(binary, profiles, mode, spec, row):
    encounter = PRESETS[mode]
    tag = row["profile"]
    with TemporaryDirectory() as work:
        if tag.startswith("starter_"):
            name = MANIFEST["specs"][spec][1]
            donor = DONORS[name]
            path = Path(work) / tag
            path.write_text(
                starter(name, (profiles / donor[:4] / (donor + ".simc")).read_text())
            )
        else:
            path = profiles / tag[:4] / tag
        if sha256(path.read_bytes()).hexdigest() != row["sha256"]:
            raise ValueError("Unexpected source profile")
        base = row["search"]["scores"]["0"]
        rings = gear(load_rings(path.read_text()), row["pairs"][0])
        n, seed = base["n"], base["seed"]
        data = simulate_report(binary, path, rings, n, seed, encounter=encounter)
        if (
            check_report(data, int(spec), rings, n, seed, 120, encounter=encounter)
            != base
        ):
            raise ValueError(f"Baseline drift {mode} {spec}")
    actor = next(p for p in data["sim"]["players"] if p["specialization"] != "Unknown")
    stats = data["sim"]["statistics"]["simulation_length"]
    return dict(
        seconds=stats["mean"],
        talents=actor["talents"],
        role=actor["role"],
        actions=sorted(
            s["name"]
            for s in actor.get("stats", [])
            if s.get("num_executes", {}).get("mean", 0) > 1
        ),
        warnings=[w for w in data.get("logs", []) if w["level"] != "trivial"],
    )


def merge(binary, profiles, work, mode):
    official = json.loads((work / f"{mode}-roster.json").read_bytes())
    extra = json.loads((work / f"starter_{mode}.json").read_bytes())
    rows = official["results"]
    missing = {k for k, v in rows.items() if v["status"] == "missing_profile"}
    if set(rows) != set(MANIFEST["specs"]) or missing != set(extra["results"]):
        raise ValueError("Incomplete roster")
    for key in [
        "revision",
        "build",
        "market_sha256",
        "encounter",
        "arguments",
        "n",
        "separate_baseline",
    ]:
        if official[key] != extra[key]:
            raise ValueError("Incompatible reports")
    if (
        official["encounter"] != mode
        or official["seed"] != SEEDS[mode]
        or official["arguments"] != PRESETS[mode].arguments()
        or not official["separate_baseline"]
        or official["market_sha256"]
        != sha256((ROOT / "ring_market.json").read_bytes()).hexdigest()
    ):
        raise ValueError("Unexpected encounter or market")
    for spec, (profile, digest) in sources().items():
        if rows[spec].get("profile") != profile or rows[spec].get("sha256") != digest:
            raise ValueError("Unexpected roster profile")
    rows.update(extra["results"])
    measured = [k for k, v in rows.items() if v["status"] == "measured"]
    with ThreadPoolExecutor(4) as pool:

        def control(spec):
            return replay(binary, profiles, mode, spec, rows[spec])

        for spec, check in zip(measured, pool.map(control, measured), strict=True):
            rows[spec]["control"] = check
    return dict(
        **{k: v for k, v in official.items() if k not in ("results", "donors")},
        starter={
            k: extra[k] for k in ("seed", "donors", "seconds", "max_child_rss_kib")
        },
        results=rows,
    )


if __name__ == "__main__":
    binary, profiles, work = [Path(p).resolve() for p in sys.argv[1:4]]
    for mode in sys.argv[4:] or SEEDS:
        report = merge(binary, profiles, work, mode)
        text = json.dumps(report, allow_nan=False, indent=2)
        (work / f"modes_{mode}.json").write_text(text + "\n")
        print(mode, len(report["results"]), flush=True)
