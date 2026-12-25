"""Measure the joint response to disabling exactly the lost bonuses on owned gear."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import csv
import json
import math
from pathlib import Path
from .market_retained import plan, sample
from .market_thresholds import BUILD, proof, receipts
from .market_effects import digest
from .market_equipment_audit import DONORS


def options(source):
    table = (source / "engine/dbc/generated/item_set_bonus.inc").read_text()
    out = {}
    for line in table.splitlines():
        if not line.startswith('  { "'):
            continue
        opt = line.split('"')[3]
        parts = line.rsplit('"', 1)[1].split(",")
        count, tree, spell = map(int, (parts[3], parts[6], parts[7]))
        if tree != -1 or not count:
            continue
        out.setdefault(spell, set()).add(f"set_bonus={opt}_{count}pc=0")
    return out


def calibrate(source, actors, stream, cache, output):
    binary = source / "engine/simc"
    if digest(binary) != BUILD:
        raise ValueError("unexpected binary")
    counts, bases, jobs = plan(stream, actors)
    overrides = options(source)
    controls = {(spec, ()) for spec in bases if spec not in DONORS}
    controls.update((spec, lost) for spec, _, _, lost in counts if spec not in DONORS)
    cache.mkdir(exist_ok=True)

    def score(key):
        spec, lost = key
        changes = []
        for spell in lost:
            (option,) = overrides[spell]
            changes.append(option)
        job = dict(jobs[spec, None], changes=changes)
        token = proof(dict(job, report="loss-v1", iterations=101, seed=67143))
        path = cache / (token + ".json")
        if not path.exists():
            spells, gear, dps = sample(binary, actors, job, iterations=100)
            temp = path.with_suffix(".tmp")
            temp.write_text(
                json.dumps(dict(token=token, spells=spells, gear=gear, dps=dps))
            )
            temp.replace(path)
        row = json.loads(path.read_bytes())
        dps = row["dps"]["mean"]
        if (
            row["token"] != token
            or row["dps"]["count"] != 100
            or not 0 < dps < math.inf
        ):
            raise ValueError("bad control")
        if set(row["spells"]) != set(bases[spec]) - set(lost):
            raise ValueError(
                ("override mismatch", key, changes, bases[spec], row["spells"])
            )
        return dps, sorted(row["gear"])

    controls = sorted(controls)
    print("controls", len(controls), flush=True)
    with ThreadPoolExecutor(max_workers=2) as pool:
        result = dict(zip(controls, pool.map(score, controls), strict=True))
    with output.open("w") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow("spec lost base disabled ratio".split())
        for spec, lost in controls:
            base, original = result[spec, ()]
            dps, gear = result[spec, lost]
            if original != gear:
                raise ValueError("changed control gear")
            writer.writerow([spec, "/".join(map(str, lost)), base, dps, dps / base])


def adjust(folder, scores, controls, output):
    with controls.open() as f:
        ratios = {(r["spec"], r["lost"]): float(r["ratio"]) for r in csv.DictReader(f)}
    previous = None
    with scores.open() as f, output.open("w") as out:
        for _, r in receipts(folder / "rust.candidates.jsonl"):
            spec = r["name"].split(".")[1]
            if spec != previous:
                out.write(next(f))
                previous = spec
            ratio = ratios[spec, "/".join(map(str, sorted(r["lost"])))]
            if not 0 < ratio < math.inf:
                raise ValueError("bad ratio")
            print(float(next(f)) * ratio, file=out)
        if next(f, None):
            raise ValueError("extra scores")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    commands = p.add_subparsers(required=True)
    for fn, fields in (
        (calibrate, "source actors stream cache output"),
        (adjust, "folder scores controls output"),
    ):
        cmd = commands.add_parser(fn.__name__)
        for arg in fields.split():
            cmd.add_argument(arg, type=lambda s: Path(s).resolve())
        cmd.set_defaults(fn=fn)
    opts = vars(p.parse_args())
    opts.pop("fn")(**opts)
