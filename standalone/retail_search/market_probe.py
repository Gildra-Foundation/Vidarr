"""Exercise the full external screen on trusted MID profiles and ring sockets."""

import argparse
import hashlib
from math import hypot
from .final import Sample
import json
from pathlib import Path
import re
import resource
from time import perf_counter
from .encounters import PRESETS
import subprocess
from .simc_live import MANIFEST, measure
from .roster import search_profile
from .audit import audit

WEB = Path(__file__).resolve().parents[2] / "apps/web"
SLOTS = ("finger1", "finger2")
GEM = re.compile(r"(?<=,gem_id=)\d+")


def load_rings(profile):
    rings = {}
    for slot in SLOTS:
        (value,) = [
            line.split("=", 1)[1]
            for line in profile.splitlines()
            if line.startswith(slot + "=")
        ]
        if len(GEM.findall(value)) != 1:
            raise ValueError(f"Expected installed gem in {slot}")
        rings[slot] = value
    return rings


def gear(rings, pair):
    return {
        slot: GEM.sub(str(gem), rings[slot])
        for slot, gem in zip(SLOTS, pair, strict=True)
    }


def quote(request):
    return json.loads(
        subprocess.check_output(
            [
                "node",
                "--experimental-transform-types",
                "--no-warnings",
                "--import",
                "./tests/auction/resolve.mjs",
                "scripts/quote-ring-gems.mjs",
            ],
            cwd=WEB,
            input=json.dumps(request),
            text=True,
        )
    )


def run(args):
    if args.profiles.name not in ("MID1", "MID2") or not args.profiles.is_dir():
        raise ValueError("Expected a pinned MID1 or MID2 directory")
    profiles = {
        p.stem.split("_", 1)[1].upper(): p
        for p in args.profiles.glob(args.profiles.name + "_*.simc")
    }
    if args.include_mid1:
        fallback = args.profiles.parent / "MID1"
        if args.profiles.name != "MID2" or not fallback.is_dir():
            raise ValueError("Expected MID2 and sibling MID1 directory")
        for p in fallback.glob("MID1_*.simc"):
            profiles.setdefault(p.stem.split("_", 1)[1].upper(), p)
    return probe(args, profiles)


def probe(args, profiles, *, donors=None):
    start = perf_counter()
    encounter = PRESETS[args.encounter]
    input_data = json.loads(args.market.read_bytes())
    rows = {}
    jobs = []
    for spec, (_, name) in MANIFEST["specs"].items():
        if donors is not None and name not in donors:
            continue
        if name not in profiles:
            rows[spec] = dict(status="missing_profile")
            continue
        path = profiles[name]
        text = path.read_text()
        rings = load_rings(text)
        jobs.append((spec, path, text, rings))
    installed = [
        [int(GEM.search(v)[0]) for v in rings.values()] for _, _, _, rings in jobs
    ]
    quotes = quote(dict(input_data, installed=installed))
    output = dict(
        build=MANIFEST["build"],
        revision=MANIFEST["revision"],
        tier="starter" if donors is not None else args.profiles.name,
        donors=donors,
        include_mid1=args.include_mid1,
        encounter=args.encounter,
        arguments=encounter.arguments(),
        separate_baseline=args.separate_baseline,
        market_sha256=hashlib.sha256(args.market.read_bytes()).hexdigest(),
        n=args.samples,
        seed=args.seed,
        results=rows,
    )
    for (spec, path, text, rings), plans in zip(jobs, quotes, strict=True):
        candidates = plans["candidates"]

        def sample(key, n, seed):
            return measure(
                args.simc,
                path,
                int(spec),
                gear(rings, candidates[key]["pair"]),
                n,
                seed,
                encounter=encounter,
            )

        seed = args.seed + int(spec) * 1000
        record = dict(
            profile=path.name,
            sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
            pairs=[p["pair"] for p in candidates],
            excluded=plans["excluded"],
        )
        try:
            result = search_profile(
                int(spec),
                text,
                range(len(candidates)),
                {},
                sample,
                seed=seed,
                budgets=(args.samples,),
                reference_n=args.samples,
                workers=4,
                baseline=0 if args.separate_baseline else None,
            )
            final = result["final"]
            audit(
                final,
                (args.samples,),
                seed + len(candidates),
                baseline=0 if args.separate_baseline else None,
            )
            winner = final["winner"]
            leader = Sample(**final["scores"][winner])
            if 0 in final["scores"]:
                baseline = Sample(**final["scores"][0])
            else:
                extra = sample(0, args.samples, seed + len(candidates) + 5)
                record["baseline_sample"] = extra
                baseline = Sample.from_simc(extra["n"], extra["dps"], extra["se"])
            gain = leader.dps - baseline.dps
            significant = gain > final["z"] * hypot(leader.se, baseline.se)
            recommended = winner if final["resolved"] and significant else 0
            record.update(
                status="measured",
                search=result,
                leader_receipt=candidates[winner],
                baseline_dps=baseline.dps,
                leader_delta_pct=100 * gain / baseline.dps,
                recommended=recommended,
                receipt=candidates[recommended],
            )
        except (
            ValueError,
            RuntimeError,
            subprocess.SubprocessError,
            KeyError,
        ) as error:
            record.update(
                status="failed", error=re.sub(r"Hash '[^']+': ", "", str(error))[:500]
            )
        rows[spec] = record
        print(spec, record["status"], record.get("error", "")[:110], flush=True)
        output.update(
            seconds=perf_counter() - start,
            max_child_rss_kib=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss,
        )
        args.output.write_text(json.dumps(output, allow_nan=False, indent=2) + "\n")
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for arg in ("simc", "profiles", "market", "output"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--samples", type=int, default=50)
    parser.add_argument("--seed", type=int, default=402000000)
    parser.add_argument("--encounter", choices=PRESETS, default="single")
    parser.add_argument("--include-mid1", action="store_true")
    parser.add_argument("--separate-baseline", action="store_true")
    report = run(parser.parse_args())
    if any(row["status"] != "measured" for row in report["results"].values()):
        raise SystemExit(1)
