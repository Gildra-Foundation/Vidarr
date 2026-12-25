"""M52: compare 226221 with and without its DBC record, per actor and exact slot."""

import argparse
import csv
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import subprocess
import tempfile
from .market_effects import digest
from .market_metadata import METADATA_ONLY
from .tarot import PATH, SPELL

SEED = 34001
EXPECTED = [SPELL, 5, 0, -1, -1]


def remove_records(raw, ids):
    seen = []

    def change(m):
        ident = int(m[2])
        if ident not in ids:
            return m[0]
        seen.append(ident)
        return m[1] + "     0, " + m[2] + ","

    result = re.sub(
        r"(?m)^(  \{ +\d+, )226221, (\d+),(?= +0, +5, +0, +-1, +-1 \},$)", change, raw
    )
    if not ids or sorted(seen) != sorted(ids):
        raise ValueError("unexpected record multiplicity")
    return result


def selection(path):
    ids = set()
    rows = []
    with path.open() as f:
        for line in f:
            row = json.loads(line)
            trace = row.get("nativeItemEffectsV1") or {}
            spells = trace.get("spells", [])
            if not any(s["spellId"] == SPELL for s in spells):
                continue
            if (
                row["status"] != "native_resolved"
                or row["nativeNoItemEffects"]
                or trace["handlers"] != []
                or len(spells) != 1
                or [
                    spells[0][k]
                    for k in (
                        "spellId",
                        "trigger",
                        "group",
                        "cooldownMs",
                        "groupCooldownMs",
                    )
                ]
                != EXPECTED
            ):
                raise ValueError("mixed or unexpected 226221 record")
            ids.add(row["itemId"])
            rows.append(row)
    if len(ids) != 32 or len(rows) != 3429:
        raise ValueError("incomplete M51 cohort")
    return ids, rows


def cases(actors, rows):
    plans = {}
    seen = {}
    for row in rows:
        spec = row["spec"]
        if spec in METADATA_ONLY:
            continue
        folder = actors / spec
        if spec not in plans:
            plan = json.loads((folder / "plans.json").read_bytes())
            expected = f"local_json={folder}/character.json,spec={folder}/specializations.json,equipment={folder}/equipment.json"
            if (folder / "armory.simc").read_text().strip() != expected:
                raise ValueError("unexpected local actor")
            inputs = [
                (folder / name).read_text()
                for name in ("character.json", "specializations.json", "equipment.json")
            ]
            plans[spec] = (plan, sha256(json.dumps(inputs).encode()).hexdigest())
        plan, player = plans[spec]
        for encoded in plan["plans"][row["snapshot"]][row["key"]]:
            slot = encoded.split("=")[0]
            if f",id={row['itemId']}," not in encoded:
                raise ValueError("item mismatch")
            key = (spec, row["key"], slot)
            case = dict(
                spec=spec,
                key=row["key"],
                slot=slot,
                id=row["itemId"],
                change=encoded,
                player=player,
                # Override the worker's fixed 100 iterations to retain 100
                # measured fights after the SimC warmup.
                args=[
                    {
                        "iterations=100": "iterations=101",
                        "report_details=0": "report_details=1",
                        "deterministic=1": "deterministic=0",
                    }.get(arg, arg)
                    for arg in plan["args"]
                ],
                seed=SEED,
            )
            if seen.setdefault(key, case) != case:
                raise ValueError("variant collision")
    if len(plans) != 38:
        raise ValueError("incomplete combat actors")
    # Spread early checks across roles and item templates.
    return sorted(seen.values(), key=lambda c: sha256(str(c).encode()).digest())


def simulate(binary, actors, case, *, iterations=100, seed=SEED):
    spec = case["spec"]
    args = case["args"]
    if args[0] != "armory.simc":
        raise ValueError("unexpected actor input")
    changes = case.get("changes")
    if changes is None:
        changes = [case["change"]] if case["change"] else []
    with tempfile.TemporaryDirectory() as tmp:
        cmd = [
            binary,
            actors / spec / args[0],
            *changes,
            *[
                f"iterations={iterations + 1}" if arg.startswith("iterations=") else arg
                for arg in args[1:]
            ],
            f"seed={seed}",
        ]
        result = subprocess.run(cmd, cwd=tmp, capture_output=True, timeout=120)
        if result.returncode:
            raise ValueError(f"{spec} {changes}: {result.stderr[-350:]}")
        data = json.loads((Path(tmp) / "report.json").read_bytes())
    sim = data["sim"]
    opts = sim["options"]
    if (
        data["git_revision"] != "18428cd"
        or data["version"] != "1210-01"
        or opts["seed"] != seed
        or opts["iterations"] != iterations + 1
        or opts["max_time"] != 120
        or not opts["fixed_time"]
    ):
        raise ValueError("simulation settings drift")
    actor = sim["players"][0]
    if not actor["name"].startswith("DpsControl") or actor["level"] != 90:
        raise ValueError("wrong actor")
    dps = actor["collected_data"]["dps"]
    if (
        not math.isfinite(dps["mean"])
        or not dps["mean"] > 0
        or dps["count"] != iterations
        or not actor["stats"]
    ):
        raise ValueError("invalid combat sample")
    return actor


def measure(binary, actors, case, disabled):
    actor = simulate(binary, actors, case)
    slot = case["slot"]
    item = actor["gear"][{"wrist": "wrists", "shoulder": "shoulders"}.get(slot, slot)]
    if (
        item["id"] != case["id"]
        or item["unknown_bonus_count"]
        or item["gildra_no_item_effects"] is not disabled
        or item.pop("gildra_item_spells_v1", None) != (None if disabled else EXPECTED)
        or item.pop("gildra_item_handlers_v1", None) != (None if disabled else [])
    ):
        raise ValueError(f"record check failed {case['change']}")
    item.pop("gildra_no_item_effects")
    item.pop("gildra_scaling_inputs_v1", None)
    collected = actor["collected_data"]
    dps = collected["dps"]
    return dict(
        dps=dps,
        gear=item,
        stats=actor["stats"],
        buffs=actor["buffs"],
        buffed=collected["buffed_stats"],
        actions=collected["action_sequence"],
    )


FIELDS = ("dps", "gear", "stats", "buffs", "buffed", "actions")


def fingerprint(builds, case):
    return sha256(json.dumps([builds, case], sort_keys=True).encode()).hexdigest()


def verified(path, builds, case):
    result = json.loads(path.read_bytes())
    diff = result["differences"]
    if (
        result["proof"] != fingerprint(builds, case)
        or result["case"] != case
        or result["builds"] != builds
        or not all(
            math.isfinite(result[k]) and result[k] > 0 for k in ("live", "control")
        )
        or diff != [k for k in FIELDS if k in diff]
        or (result["live"] != result["control"] and "dps" not in diff)
    ):
        raise ValueError("invalid comparison")
    return result


def report(directory, builds, jobs, target, partial):
    totals = Counter(j["spec"] for j in jobs)
    counts = {spec: Counter() for spec in totals}
    for case in jobs:
        path = directory / (fingerprint(builds, case) + ".json")
        if partial and not path.exists():
            continue
        result = verified(path, builds, case)
        c = counts[case["spec"]]
        c["checked"] += 1
        c["different"] += bool(result["differences"])
        c.update(result["differences"])
    tmp = target.with_suffix(".tmp")
    with tmp.open("w") as f:
        out = csv.writer(f, lineterminator="\n")
        keys = ["checked", "different", *FIELDS]
        out.writerow(["spec", "expected", *keys])
        for spec in sorted(totals):
            out.writerow([spec, totals[spec], *[counts[spec][k] for k in keys]])
    tmp.replace(target)
    print(builds, len(jobs), sum(counts.values(), Counter()))


def run(args, rows):
    live = args.source / "engine/simc"
    disabled = args.control / "engine/simc"
    builds = [digest(live), digest(disabled)]
    if builds[0] == builds[1]:
        raise ValueError("identical binaries")
    args.output.mkdir(exist_ok=True)
    jobs = cases(args.actors, rows)

    if len(jobs) != 2993 or len({c["key"] for c in jobs}) != 235:
        raise ValueError("unexpected variant count")
    if args.report:
        return report(args.output, builds, jobs, args.report, args.partial)

    def pair(case):
        proof = fingerprint(builds, case)
        path = args.output / (proof + ".json")
        if path.exists():
            return verified(path, builds, case)
        a = measure(live, args.actors, case, False)
        b = measure(disabled, args.actors, case, True)
        diff = [k for k in a if a[k] != b[k]]
        result = dict(
            proof=proof,
            builds=builds,
            case=case,
            live=a["dps"]["mean"],
            control=b["dps"]["mean"],
            differences=diff,
        )
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(result))
        tmp.replace(path)
        return result

    print(builds, len(jobs), flush=True)
    counts = Counter()
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(pair, case) for case in jobs]
        try:
            for n, f in enumerate(as_completed(futures), 1):
                result = f.result()
                counts[tuple(result["differences"])] += 1
                if n % 50 == 0 or n == len(jobs):
                    print(n, counts, flush=True)
        except BaseException:
            for f in futures:
                f.cancel()
            raise


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arg in ("source", "control", "cohort", "actors", "output"):
        p.add_argument(arg, type=lambda s: Path(s).resolve())
    p.add_argument("--workers", type=int, default=2)
    modes = p.add_mutually_exclusive_group()
    modes.add_argument("--prepare", action="store_true")
    modes.add_argument("--report", type=Path)
    p.add_argument("--partial", action="store_true")
    args = p.parse_args()
    if args.partial and not args.report:
        p.error("--partial requires --report")
    ids, rows = selection(args.cohort)
    original = (args.source / PATH).read_text()
    modified = remove_records(original, ids)
    if args.prepare:
        if (
            args.control.samefile(args.source)
            or (args.control / PATH).samefile(args.source / PATH)
            or (args.control / PATH).read_text() != original
        ):
            raise ValueError("expected separate fresh copy")
        (args.control / PATH).write_text(modified)
    else:
        if (args.control / PATH).read_text() != modified:
            raise ValueError("unexpected control edits")
        run(args, rows)
