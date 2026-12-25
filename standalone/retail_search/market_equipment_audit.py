"""Reconcile both M62 loadout searches, preserving the metadata-only boundary."""

from collections import Counter
import csv
from hashlib import sha256
import json
from pathlib import Path
import argparse
from .market_set_combat import read
from .market_thresholds import FIELDS

DONORS = {"holy-paladin": "protection-paladin", "mistweaver-monk": "windwalker-monk"}


def group(name, realm, marker):
    snapshot, spec = name.split(".")
    donor = DONORS.get(spec)
    if marker.get("donor") != donor or marker.get("metadataOnly", False) is not bool(
        donor
    ):
        raise ValueError("unexpected combat eligibility")
    return snapshot, spec, realm


def audit(folder, output):
    for suffix in ("csv", "jsonl"):
        with (folder / ("rust." + suffix)).open("rb") as a, (
            folder / ("native." + suffix)
        ).open("rb") as b:
            while True:
                block = a.read(1024 * 1024)
                if block != b.read(1024 * 1024):
                    raise ValueError("equipment trials differ")
                if not block:
                    break
    groups = {}
    with (folder / "rust.csv").open() as f:
        for r in csv.DictReader(f):
            spec = r["spec"]
            key = r["snapshot"], spec, int(r["realm"])
            if (
                key in groups
                or r["donor"] != DONORS.get(spec, "")
                or int(r["metadata_only"]) != int(spec in DONORS)
                or int(r["no_profile"])
            ):
                raise ValueError("missing or ambiguous profile")
            groups[key] = r
    if len(groups) != 280 or set(Counter(k[1] for k in groups).values()) != {7}:
        raise ValueError("incomplete coverage")
    lots = Counter()
    legal = Counter()
    with (folder / "rust.jsonl").open() as f:
        for line in f:
            name, realm, _, _, offers, options, *extra = json.loads(line)
            if len(extra) > 1:
                raise ValueError("extra fields")
            key = group(name, realm, extra[0] if extra else {})
            lots[key] += len(offers)
            legal[key] += len(options) * len(offers)
    scenarios = Counter()
    affordable = Counter()
    totals = Counter()
    reference = {}
    pending = set()
    for version in ("rust", "native"):
        rows = read(folder / (version + ".sets.jsonl"))
        minima = {}
        for k, r in rows.items():
            key = group(k[0], k[1], r)
            if version == "rust":
                scenarios[key] += 1
                affordable[key] += int(r["total"] is not None)
        with (folder / (version + ".candidates.jsonl")).open() as f:
            for line in f:
                r = json.loads(line)
                k = tuple(r[field] for field in FIELDS)
                key = group(k[0], k[1], r)
                if (
                    k not in rows
                    or key not in groups
                    or r["modelWarning"] != "set_bonus_unmodeled"
                ):
                    raise ValueError("unknown threshold")
                cost = sum(p[4] for p in r["purchases"])
                if not 0 < cost == r["total"] <= 12500000:
                    raise ValueError("bad price")
                minima[k] = min(cost, minima.get(k, cost))
                token = sha256(json.dumps(r, sort_keys=True).encode()).digest()
                if version == "rust":
                    if token in pending:
                        raise ValueError("duplicate candidate")
                    pending.add(token)
                    totals[key] += 1
                else:
                    pending.remove(token)
        expected = {k: r["total"] for k, r in rows.items()}
        if minima != {k: v for k, v in expected.items() if v is not None}:
            raise ValueError("minimum cost differs")
        if version == "rust":
            reference = expected
        elif reference != expected or pending:
            raise ValueError("threshold streams disagree")
    if set(lots) - groups.keys() or set(scenarios) - groups.keys():
        raise ValueError("misrouted trial")
    with output.open("w") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(
            [*next(iter(groups.values())), "thresholds", "affordable", "candidates"]
        )
        for key, row in groups.items():
            if lots[key] != int(row["usable"]) or legal[key] != int(row["legal"]):
                raise ValueError("slot counts differ")
            writer.writerow(
                [*row.values(), scenarios[key], affordable[key], totals[key]]
            )
    print(
        len(groups),
        sum(lots.values()),
        sum(legal.values()),
        len(reference),
        sum(affordable.values()),
        sum(totals.values()),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("folder", type=Path)
    p.add_argument("output", type=Path)
    audit(**vars(p.parse_args()))
