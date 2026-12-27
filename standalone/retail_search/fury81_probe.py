"""Probe raw auction variants on the intact level-81 Mountain Thane actor."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from time import perf_counter

from .fury_build import Native
from .ring_replay import encode

PROFILE = Path(__file__).resolve().parents[1] / "fury-poc/hero.simc"
PROFILE_HASH = "cfe04d327a061653c7560daf6d62889e5ca083b524e5bf0d4f1cb633b19fceb7"
LOTS_HASH = "449777a446401fd68af4f5cacd17c74deb482c0c5827052fa4be3b73f431ed3e"


def profile():
    raw = PROFILE.read_bytes()
    if sha256(raw).hexdigest() != PROFILE_HASH:
        raise ValueError("unverified character")
    return raw.decode()


def report_name(slot):
    return {"wrist": "wrists", "shoulder": "shoulders"}.get(slot, slot)


def command(change, slot):
    value = encode(change)
    if slot.startswith("trinket"):
        value = value.removeprefix("gildra_candidate")
    return slot + "=" + value


def changes(path):
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != LOTS_HASH:
        raise ValueError("unexpected market inputs")
    items = {}
    for region in map(json.loads, raw.splitlines()):
        for candidate in region["admitted"]:
            item = candidate["change"]
            # Keep bonus list order and the full physical modifiers.
            items[json.dumps(item, separators=(",", ":"))] = item
    return list(items.values())


def batch(binary, template, requests):
    parts = []
    slots = []
    for i, change in enumerate(requests):
        slot = change["slot"]
        parts.append(
            f"warrior=gildra_variant_{i}\n{template}\ntemporary_enchant=disabled\nactions=wait,sec=1\n"
            + command(change, slot)
            + "\n"
        )
        slots.append(report_name(slot))
    with TemporaryDirectory() as work:
        (Path(work) / "probe.simc").write_text("".join(parts))
        run = subprocess.run(
            [
                binary,
                "probe.simc",
                "iterations=1",
                "threads=1",
                "max_time=1",
                "fixed_time=1",
                "vary_combat_length=0",
                "optimal_raid=0",
                "desired_targets=1",
                "report_details=1",
                "json2=probe.json",
            ],
            cwd=work,
            capture_output=True,
            timeout=120,
            env=dict(os.environ, GILDRA_VARIANT_REPORT_SLOTS=",".join(slots)),
        )
        if run.returncode:
            if len(requests) == 1:
                return [dict(change=requests[0], error="native_failure")]
            k = len(requests) // 2
            return batch(binary, template, requests[:k]) + batch(
                binary, template, requests[k:]
            )
        report = json.loads((Path(work) / "probe.json").read_bytes())
    if report["git_revision"] != "18428cd" or not report["no_networking"]:
        raise ValueError("unexpected simulator")
    output = []
    for i, (change, slot, player) in enumerate(
        zip(requests, slots, report["sim"]["players"], strict=True)
    ):
        if player["name"] != f"gildra_variant_{i}":
            raise ValueError("mismatched probe")
        item = player.get("gear", {}).get(slot)
        if not item or item.get("id") != change["itemId"]:
            output.append(dict(change=change, error="missing_item"))
        else:
            output.append(dict(change=change, item=item))
    return output


def run(root, folder):
    start = perf_counter()
    binary = Native.ENCHANTS.executable(root)
    Native.ENCHANTS.verify(binary)
    template = profile().split("\n", 1)[1]
    items = changes(folder / "raw.jsonl")
    pages = [items[i : i + 64] for i in range(0, len(items), 64)]
    tmp = folder / "metadata.tmp"
    with ThreadPoolExecutor(max_workers=2) as pool, tmp.open("w") as f:
        for i, results in enumerate(
            pool.map(lambda p: batch(binary, template, p), pages), 1
        ):
            for row in results:
                print(json.dumps(row, separators=(",", ":")), file=f)
            f.flush()
            print(i, len(pages), round(perf_counter() - start, 2), flush=True)
    tmp.replace(folder / "metadata.jsonl")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=lambda s: Path(s).resolve())
    p.add_argument("folder", type=Path)
    run(**vars(p.parse_args()))
