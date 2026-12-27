"""Rebuild M71 joint controls, optionally using the M76 native raid model."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from collections import Counter
import time

from .fury_build import Native
from .fury_combinations import BUDGET
from .fury_confirm import run as confirm
from .fury_slot_combat import build, profile
from .fury_rank import score, retained, SQUISH_ANSWERS
from .fury_report import write
from .market_effects import digest

TRIALS = 750
SEED = 181003


def purchases(folder):
    with (folder / "joint.jsonl").open("rb") as rows, (
        folder / "verified.jsonl"
    ).open() as receipts:
        for index, (line, check) in enumerate(
            zip(rows, map(json.loads, receipts), strict=True)
        ):
            r = json.loads(line)
            if (
                not check["compatible"]
                or not check["priceVerified"]
                or check["index"] != index
                or check["receipt"] != sha256(line.rstrip(b"\r\n")).hexdigest()
                or r["realm"] != check["realm"]
                or check["kind"] != "joint"
                or check["cost"] != r["cost"]
                or not 0 < r["cost"] <= BUDGET
                or len(check["levels"]) != len(r["parts"])
            ):
                raise ValueError(f"unverified receipt {index}")
            yield r, check


def run(root, exe, output, workers, *, native_raid=False):
    rows = list(purchases(root / "m71"))
    counts = Counter(r["realm"] for r, _ in rows)
    if len(counts) != 7 or set(counts.values()) != {5}:
        raise ValueError("incomplete joint controls")
    answers = root / "m69/answers.txt"
    if digest(answers) != SQUISH_ANSWERS:
        raise ValueError("unexpected allocations")
    encode = build(root / "m60/coated.txt", answers)
    lines = [retained(encode([]), [], venom=native_raid)]
    for r, _ in rows:
        changes = [(slot, key) for slot, key, *_ in r["parts"]]
        lines.append(retained(encode(changes), changes, venom=native_raid))
    folder = root / ("m76/joint" if native_raid else "m71")
    folder.mkdir(exist_ok=True, parents=True)
    actor = folder / "actor.simc"
    actor.write_text(profile())
    options = dict(raid="combined,skyfury", provisions=True) if native_raid else {}
    start = time.monotonic()
    base, *scores = score(exe, actor, lines, TRIALS, workers, bloodlust=True, **options)
    ready = time.monotonic()
    commands = [r["commands"] for r, _ in rows]
    confirm(
        root, folder, TRIALS, workers, SEED, commands=commands, version=Native.ENCHANTS
    )
    print("rust_fights", ready - start, "simc_fights", time.monotonic() - ready)
    checked = {}
    with (folder / "confirm.jsonl").open() as f:
        for check in map(json.loads, f):
            cmd = tuple(check["cmd"])
            if cmd in checked or check["n"] != TRIALS or check["seed"] != SEED:
                raise ValueError("unexpected confirmation")
            checked[cmd] = check
    if set(checked) != {()} | set(map(tuple, commands)):
        raise ValueError("unverified loadout")
    native = checked[()]["dps"]
    report = []
    for (r, receipt), rust in zip(rows, scores, strict=True):
        check = checked[tuple(r["commands"])]
        if check["levels"] != receipt["levels"]:
            raise ValueError("level drift")
        reference = check["dps"]
        report.append(
            dict(
                realm=r["realm"],
                slots=len(r["parts"]),
                cost_copper=r["cost"],
                lost=len(receipt["lost"]),
                gained=len(receipt["gained"]),
                rust_base=round(base, 2),
                simc_base=round(native, 2),
                rust_dps=round(rust, 2),
                simc_dps=round(reference, 2),
                se=round(check["se"], 2),
                simc_gain_pp=round(100 * (reference / native - 1), 5),
                gain_error_pp=round(100 * (rust / base - reference / native), 5),
                receipt=receipt["receipt"],
            )
        )
        if native_raid:
            error = 100 * (rust / reference - 1)
            report[-1].update(
                dps_error_pct=round(error, 5),
                abs_dps_error_pct=round(abs(error), 5),
                abs_dps_error=round(abs(rust - reference), 2),
            )
    write(output, report)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arg in ("root", "exe", "output"):
        p.add_argument(arg, type=lambda s: Path(s).resolve())
    p.add_argument("--workers", type=int, default=6)
    p.add_argument(
        "--native-raid",
        action="store_true",
        help="enable passive raid effects, Skyfury, provisions and Venomcursed drivers",
    )
    run(**vars(p.parse_args()))
