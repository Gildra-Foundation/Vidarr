"""Reprobe raw auction variants on the archived level-90 Slayer without combat."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter

from .fury81_probe import batch
from .fury90_import import archive
from .fury_build import Native

RAW = "c796db2b8e4ea9b26ebda46ae91cac951e365302277b8422380bee0dede216e7"


def changes(folder):
    raw = (folder / "raw.jsonl").read_bytes()
    if sha256(raw).hexdigest() != RAW:
        raise ValueError("unexpected market or actor restrictions")
    variants = {}
    for market in map(json.loads, raw.splitlines()):
        for row in market["admitted"]:
            change = row["change"]
            variants[json.dumps(change, sort_keys=True)] = change
    return list(variants.values())


def probe(root, folder, workers=2):
    start = perf_counter()
    binary = Native.ENCHANTS.executable(root)
    Native.ENCHANTS.verify(binary)
    template = archive()[0].split("\n", 1)[1]
    requests = changes(folder)
    pages = [requests[i : i + 64] for i in range(0, len(requests), 64)]
    tmp = folder / "metadata.tmp"
    with ThreadPoolExecutor(max_workers=workers) as pool, tmp.open("w") as f:
        for i, results in enumerate(
            pool.map(lambda p: batch(binary, template, p), pages), 1
        ):
            for row in results:
                print(json.dumps(row, separators=(",", ":")), file=f)
            f.flush()
            print(i, len(pages), round(perf_counter() - start, 2), flush=True)
    tmp.replace(folder / "metadata.jsonl")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=lambda s: Path(s).resolve())
    parser.add_argument("folder", type=Path)
    probe(**vars(parser.parse_args()))
