"""SimC fallback for all streamed set receipts. Reuse M59 only on an exact job match."""

import argparse
from itertools import islice
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import time
from .legacy_effect import cases
from .market_effects import digest
from .market_set_combat import measure, read, validate_receipt

BUILD = "94751ab5d42ee428ff4f30b34d45e4c7b0a06dad50d7934bb02ca7710fdab7a0"
FIELDS = ("name", "realm", "setId", "count", "spell")


def receipts(path):
    with path.open() as f:
        for line in f:
            row = json.loads(line)
            if row["modelWarning"] != "set_bonus_unmodeled":
                raise ValueError("missing warning")
            validate_receipt(row)
            yield tuple(row[k] for k in FIELDS), row


def audit(folder):
    expected = read(folder / "rust.sets.jsonl")
    requests = {}
    minima = {}
    unique = set()
    for key, r in receipts(folder / "rust.candidates.jsonl"):
        snapshot, spec = r["name"].split(".")
        minima[key] = min(minima.get(key, r["total"]), r["total"])
        for _, item, k, _, _ in r["purchases"]:
            request = dict(spec=spec, snapshot=snapshot, key=k, itemId=item)
            if requests.setdefault((spec, snapshot, k), request) != request:
                raise ValueError("variant drift")
        unique.add(sha256(json.dumps(r, sort_keys=True).encode()).digest())
    if len(unique) != 54727 or minima != {
        k: r["total"] for k, r in expected.items() if r["total"] is not None
    }:
        raise ValueError("threshold coverage drift")
    for _, r in receipts(folder / "native.candidates.jsonl"):
        unique.remove(sha256(json.dumps(r, sort_keys=True).encode()).digest())
    if unique:
        raise ValueError("missing native comparisons")
    return minima, requests


def job_for(by_slot, row, parts):
    spec = row["name"].split(".")[1]
    changes = []
    expected = []
    for raw, item, k, *_ in sorted(parts):
        slot = raw.lower().replace("trinket_", "trinket").replace("finger_", "finger")
        c = by_slot[spec, k, slot]
        if c["id"] != item:
            raise ValueError("wrong variant item")
        changes.append(c["change"])
        expected.append((slot, item, row["setId"]))
    return dict(
        {k: c[k] for k in ("spec", "player", "args", "seed")},
        changes=changes,
        expected=expected
        + (
            [(None, i, row["setId"]) for i in row.get("retainedIds", [])]
            if len(parts) == len(row["purchases"])
            else []
        ),
    )


def proof(job):
    return sha256(json.dumps([BUILD, job], sort_keys=True).encode()).hexdigest()


def batches(folder, actors):
    minima, requests = audit(folder)
    by_slot = {
        (c["spec"], c["key"], c["slot"]): c for c in cases(actors, requests.values())
    }
    seen = set()

    def stream(stage):
        for key, row in receipts(folder / "rust.candidates.jsonl"):
            if stage != "all" and row["total"] != minima[key]:
                continue
            if stage == "components":
                groups = [[p] for p in row["purchases"]]
            else:
                groups = [row["purchases"]]
            for group in groups:
                job = job_for(by_slot, row, group)
                base = dict(job, changes=[], expected=[])
                for task in (base, job):
                    token = proof(task)
                    if token not in seen:
                        seen.add(token)
                        yield token, task

    for stage in ("minimum", "components", "all"):
        yield stage, stream(stage)


def cached(path, token):
    row = json.loads(path.read_bytes())
    if row["proof"] != token or not 0 < row["dps"] < float("inf"):
        raise ValueError("invalid combat cache")
    return row["dps"]


def run(binary, actors, folder, output, workers):
    if digest(binary) != BUILD:
        raise ValueError("expected M51")
    output.mkdir(exist_ok=True)
    start = time.monotonic()

    def score(entry):
        token, job = entry
        path = output / (token + ".json")
        if path.exists():
            cached(path, token)
            return 0
        value = measure(binary, actors, job)
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(dict(proof=token, dps=value)))
        temp.replace(path)
        return 1

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for stage, stream in batches(folder, actors):
            n = new = 0
            while chunk := list(islice(stream, 128)):
                new += sum(pool.map(score, chunk))
                n += len(chunk)
                print(stage, n, new, round(time.monotonic() - start, 2))
            print("finished", stage, n, new)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arg in ("binary", "actors", "folder", "output"):
        p.add_argument(arg, type=lambda s: Path(s).resolve())
    p.add_argument("--workers", type=int, default=3)
    run(**vars(p.parse_args()))
