"""Common random numbers for Fury market candidates. No SimC scores in ranking."""

import argparse
from pathlib import Path
import json
import subprocess
import time
from .fury_slot_combat import build, profile
from .fury_screen import offers
from .market_effects import digest

SQUISH_ANSWERS = "5b5307b36acb8b5a08fe4486486538b227bc5e3c059cbe7f47ea2b4aa0881232"

PROCS = {
    "TRINKET_1": 344,
    "TRINKET_2": 344,
    "MAIN_HAND": 344,
    "OFF_HAND": 331,
    "WRIST": 331,
}


def retained(line, changes, *, venom=False):
    changed = {s for s, _ in changes}
    hosts = PROCS | {"LEGS": 344, "NECK": 344} if venom else PROCS
    return (
        line.rstrip()
        + " "
        + " ".join(str(0 if s in changed else level) for s, level in hosts.items())
        + "\n"
    )


def score(
    exe,
    actor,
    lines,
    trials,
    workers,
    active=True,
    *,
    bloodlust=False,
    raid=None,
    provisions=False,
    seed=171301,
):
    unique = dict.fromkeys(lines)
    data = subprocess.run(
        [
            exe,
            str(workers),
            str(trials),
            str(seed),
            "--native",
            "120",
            *(["--bloodlust-ms", "0"] if bloodlust else []),
            *(["--raid", raid] if raid else []),
            *(["--provisions"] if provisions else []),
            "--market-effects" if active else "--plate-stats",
            actor,
        ],
        input="".join(unique),
        text=True,
        stdout=subprocess.PIPE,
        check=True,
    )
    scores = {}
    for line, row in zip(unique, data.stdout.splitlines(), strict=True):
        dps, _, n = row.split()
        if int(n) != trials or not 0 < float(dps) < float("inf"):
            raise ValueError("invalid trial")
        scores[line] = float(dps)
    return [scores[line] for line in lines]


def run(
    exe,
    root,
    out,
    trials,
    workers,
    active=True,
    *,
    bloodlust=False,
    squish=False,
    native_raid=False
):
    if native_raid:
        if not active:
            raise ValueError("raid control requires host effects")
        bloodlust = squish = True
    start = time.monotonic()
    out.mkdir(exist_ok=True, parents=True)
    actor = out / "actor.simc"
    actor.write_text(profile())
    answers = root / ("m69/answers.txt" if squish else "m56/answers.txt")
    if squish and digest(answers) != SQUISH_ANSWERS:
        raise ValueError("unverified market allocations")
    encode = build(root / "m60/coated.txt", answers)
    lines = {}
    rows = []

    def add(cmd, changes):
        line = encode(changes)
        if active:
            line = retained(line, changes, venom=native_raid)
        if lines.setdefault(cmd, line) != line:
            raise ValueError("ambiguous simulator change")

    add("", [])
    for cmd, row in offers(root / "m49/catalog", root / "m62/staged/rust.jsonl"):
        add(cmd, [(row[3], row[1])])
        rows.append((cmd, row))
    prepared = time.monotonic()
    dps = score(
        exe,
        actor,
        list(lines.values()),
        trials,
        workers,
        active,
        bloodlust=bloodlust,
        raid="combined,skyfury" if native_raid else None,
        provisions=native_raid,
    )
    scores = dict(zip(lines, dps, strict=True))
    with (out / "rank.jsonl").open("w") as f:
        for cmd, row in rows:
            print(json.dumps([cmd, row, scores[cmd], scores[""]]), file=f)
    print(
        len(rows),
        len(lines),
        len(set(lines.values())),
        scores[""],
        "prepare",
        prepared - start,
        "total",
        time.monotonic() - start,
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arg in ("exe", "root", "out"):
        p.add_argument(arg, type=Path)
    p.add_argument("--trials", type=int, default=80)
    p.add_argument("--workers", type=int, default=6)
    p.add_argument("--bare", action="store_false", dest="active")
    p.add_argument("--bloodlust", action="store_true")
    p.add_argument("--squish", action="store_true")
    p.add_argument("--native-raid", action="store_true")
    run(**vars(p.parse_args()))
