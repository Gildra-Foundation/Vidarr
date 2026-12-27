"""Measure short-run noise and long-run errors on preselected bare auction swaps."""

import argparse
from collections import defaultdict
import json
from pathlib import Path
from statistics import mean

from .fury_build import Native
from .fury_confirm import run as confirm
from .fury_coverage import coverage
from .fury_rank import score, retained, SQUISH_ANSWERS
from .fury_report import write
from .fury_screen import offers
from .fury_slot_combat import build, profile
from .market_effects import digest

N = 2000
SEED = 311903


def select(rows, reasons, levels):
    # One observation per distinct command. Do not rank by predicted or
    # measured DPS. Resolve aliases by purchase cost, then by lot identity.
    by_slot = defaultdict(dict)
    for cmd, row in rows:
        realm, key, (lot, price, _), slot, item, *_ = row
        if reasons[cmd]:
            continue
        entry = (levels[key], price, item, cmd, realm, lot, key)
        group = by_slot[slot]
        if cmd in group and group[cmd][0] != entry[0]:
            raise ValueError("conflicting level")
        group[cmd] = min(entry, group.get(cmd, entry))
    for slot, group in sorted(by_slot.items()):
        entries = sorted(group.values())
        if len(entries) < 2:
            raise ValueError("insufficient slot coverage")
        high = min(entries, key=lambda r: (-r[0], *r[1:]))
        entries.remove(high)
        for label, entry in (("middle", entries[len(entries) // 2]), ("highest", high)):
            level, cost, item, cmd, realm, lot, key = entry
            yield dict(
                slot=slot,
                stratum=label,
                realm=realm,
                auction=lot,
                item=item,
                level=level,
                cost_copper=cost,
                key=key,
                cmd=cmd,
            )


def controls(root):
    answers = root / "m69/answers.txt"
    if digest(answers) != SQUISH_ANSWERS:
        raise ValueError("unverified answers")
    levels = {}
    with answers.open() as f:
        for line in f:
            if line.startswith("72 "):
                r = line.split()
                if r[3] != "stats":
                    continue
                if levels.setdefault(r[2], int(r[4])) != int(r[4]):
                    raise ValueError("conflicting level")
    rows = list(offers(root / "m49/catalog", root / "m62/staged/rust.jsonl"))
    probes = list(select(rows, coverage(root, rows), levels))
    if len(probes) != 32:
        raise ValueError("incomplete slot coverage")
    return probes


def run(root, exe, output, workers):
    probes = controls(root)
    folder = root / "m77/slots"
    folder.mkdir(parents=True, exist_ok=False)
    (folder / "controls.json").write_text(json.dumps(probes, indent=2) + "\n")
    actor = folder / "actor.simc"
    actor.write_text(profile())
    encode = build(root / "m60/coated.txt", root / "m69/answers.txt")
    lines = [retained(encode([]), [], venom=True)]
    for p in probes:
        changes = [(p["slot"], p["key"])]
        lines.append(retained(encode(changes), changes, venom=True))

    def fight(trials):
        return score(
            exe,
            actor,
            lines,
            trials,
            workers,
            bloodlust=True,
            raid="combined,skyfury",
            provisions=True,
        )

    fast_base, *fast = fight(20)
    base, *long = fight(N)
    commands = [[p["cmd"]] for p in probes]
    confirm(root, folder, N, workers, SEED, commands=commands, version=Native.ENCHANTS)
    with (folder / "confirm.jsonl").open() as f:
        checks = {tuple(x["cmd"]): x for x in map(json.loads, f)}
    if set(checks) != {()} | set(map(tuple, commands)) or any(
        (x["n"], x["seed"]) != (N, SEED) for x in checks.values()
    ):
        raise ValueError("incomplete standalone comparison")
    ref = checks[()]["dps"]
    report = []
    for p, a, b in zip(probes, fast, long, strict=True):
        check = checks[p["cmd"],]
        if check["levels"] != [p["level"]]:
            raise ValueError("level drift")
        d = check["dps"]
        report.append(
            dict((k, v) for k, v in p.items() if k != "cmd")
            | dict(
                rust_base=round(base, 3),
                simc_base=round(ref, 3),
                rust=round(b, 3),
                simc=round(d, 3),
                se=round(check["se"], 3),
                dps_error_pct=round(100 * (b / d - 1), 6),
                gain_pp=round(100 * (d / ref - 1), 6),
                short_error_pp=round(100 * (a / fast_base - d / ref), 6),
                gain_error_pp=round(100 * (b / base - d / ref), 6),
            )
        )
    write(output, report)
    for field in ("dps_error_pct", "short_error_pp", "gain_error_pp"):
        print(
            field,
            mean(abs(r[field]) for r in report),
            max(abs(r[field]) for r in report),
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arg in ("root", "exe", "output"):
        p.add_argument(arg, type=lambda s: Path(s).resolve())
    p.add_argument("--workers", type=int, default=6)
    run(**vars(p.parse_args()))
