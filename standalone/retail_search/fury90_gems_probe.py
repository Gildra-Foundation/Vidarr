"""M82. Check each static offer on its actual retained host before ranking."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from .fury90_combat import control
from .fury90_gems import CATALOG, Choice, offers
from .fury90_import import SLOTS, verify_actor
from .fury90_screen import profile
from .fury_build import Native
from .fury_report import write

WEB = Path(__file__).resolve().parents[2] / "apps/web"
OUTPUT = WEB.parents[1] / "docs/gildra-engine/fury90-gems-coverage-m82.csv"


def catalog(folder, receipts=None):
    task = subprocess.run(
        [
            "node",
            "--experimental-transform-types",
            "--no-warnings",
            "--import",
            "./tests/auction/resolve.mjs",
            "scripts/replay-auction-fury90-gems.mjs",
            folder / "gear.json",
            *([receipts] if receipts else []),
        ],
        cwd=WEB,
        stdout=subprocess.PIPE,
        check=True,
        timeout=300,
    )
    return task.stdout


def probe(binary, folder, actor, choices):
    lines, _, consumes = actor
    talents = next(s.split("=", 1)[1] for s in lines if s.startswith("talents="))
    setup = []
    for i, choice in enumerate(choices):
        setup.extend(
            [f"warrior=socket_{i}", *lines[1:], *choice.commands, "actions=wait,sec=1"]
        )
    with TemporaryDirectory(dir=folder) as temp:
        path = Path(temp)
        (path / "probe.simc").write_text("\n".join(setup) + "\n")
        subprocess.run(
            [
                binary,
                "probe.simc",
                "iterations=1",
                "threads=1",
                "fixed_time=1",
                "vary_combat_length=0",
                "max_time=1",
                "desired_targets=1",
                "report_details=1",
                "json2=probe.json",
            ],
            cwd=path,
            check=True,
            capture_output=True,
            timeout=120,
        )
        report = json.loads((path / "probe.json").read_bytes())
    if report["git_revision"] != "18428cd" or not report["no_networking"]:
        raise ValueError("unexpected SimC revision")
    players = {p["name"]: p for p in report["sim"]["players"]}
    if len(players) != len(choices):
        raise ValueError("incomplete socket intake")
    for i in range(len(choices)):
        p = players[f"socket_{i}"]
        verify_actor(p, talents)
        if any(p[k] != v for k, v in consumes.items()):
            raise ValueError("unexpected consumables")
        yield p["gear"]


def verify(base, actual, choice):
    if set(actual) != set(base):
        raise ValueError("incomplete gear")
    expected = base.copy()
    for v in choice.selected:
        slot = SLOTS[v.slot]
        item = expected[slot].copy()
        item["encoded_item"] += f",{v.kind}_id={v.id}"
        stats = item["gildra_applied_stats_v1"].copy()
        stats[0] += v.strength
        for i, value in enumerate(v.ratings, 27):
            stats[i] += value
        item["gildra_applied_stats_v1"] = stats
        expected[slot] = item
    if actual != expected:
        raise ValueError(f"unverified stat or equipment change: {choice.parts}")


def check(binary, folder, actor, gear, choices, *, workers=1):
    if workers < 1:
        raise ValueError("one or more workers required")
    pages = [choices[i : i + 48] for i in range(0, len(choices), 48)]

    def validate(page):
        for c, native in zip(page, probe(binary, folder, actor, page), strict=True):
            verify(gear, native, c)

    if workers == 1:
        for page in pages:
            validate(page)
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            list(pool.map(validate, pages))


def run(root, output=OUTPUT, *, fetch_catalog=catalog, workers=1):
    folder = root / "m82/gems"
    folder.mkdir(exist_ok=True, parents=True)
    binary = Native.ENCHANTS.executable(root)
    Native.ENCHANTS.verify(binary)
    actor = profile()
    (gear,) = probe(binary, folder, actor, [Choice((), 0)])
    _, equipped = control()
    for slot, item in equipped.items():
        host = gear[SLOTS[slot]]
        stats = host["gildra_applied_stats_v1"]
        if (
            host["id"] != item.ident
            or len(stats) != 46
            or (stats[0], tuple(stats[27:31])) != (item.strength, item.ratings)
        ):
            raise ValueError("unexpected Armory allocation")
    (folder / "gear.json").write_text(json.dumps(gear))
    raw = fetch_catalog(folder)
    if sha256(raw).hexdigest() != CATALOG:
        raise ValueError("unexpected commodity ladders or supported choices")
    unique, coverage = {}, []
    for region in json.loads(raw)["regions"]:
        for entry in region["coverage"]:
            coverage.append(
                dict(
                    snapshot=region["snapshot"], markets=len(region["realms"]), **entry
                )
            )
        for v in offers(region):
            unique[v.key] = Choice((v,), v.units[0])
    check(binary, folder, actor, gear, list(unique.values()), workers=workers)
    print("verified single host commands", len(unique), flush=True)
    (folder / "verified.json").write_bytes(raw)
    write(output, coverage)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=lambda s: Path(s).resolve())
    run(**vars(parser.parse_args()))
