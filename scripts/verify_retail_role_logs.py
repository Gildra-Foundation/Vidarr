"""Cross-check two pinned historical Raider.IO samples. No network or log export."""

import argparse
import hashlib
import io
import json
import zipfile
from collections import Counter
from pathlib import Path

from retail_role_log import analyze

SOURCE = ("https://github.com/RaiderIO/keystone.guru/blob/"
          "e15f39952a47bfc9377d78e014e4cfd6efa57192/tests/CombatLogs/mn_s1/")
FILES = {
    "WoWCombatLog-061126_213150_10_magisters-terrace.zip":
        "59902d96e6a1eb0052eecb216fe8490a215b6e5958a5e96651bd85beb1c4919a",
    "WoWCombatLog-061126_213150_10_pit-of-saron.zip":
        "b674ee0a7c10499472c8b5e16833b376b3f5fc2447f8171afed93399c45b4185",
}


def check(condition):
    if not condition:
        raise ValueError("Historical control mismatch")


def independent(stream, expected, totals):
    # These pinned records have no embedded commas in actor/spell names.
    # Decode event suffixes from the end without the reader's CSV offsets.
    n = 0
    fight = None
    for line in stream:
        fields = line.strip().split(b"  ", 1)[-1].split(b",")
        event = fields[0]
        if event == b"ENCOUNTER_START":
            fight = expected[n]
            check(fight["encounter"] == int(fields[1]))
            players = {}
            healer = Counter()
            tank = Counter()
        if not fight:
            continue
        if event == b"COMBATANT_INFO":
            players[fields[1]] = int(fields[25])
        if event in (b"SPELL_HEAL", b"SPELL_PERIODIC_HEAL") and players.get(fields[1]) == 257:
            healer["heals"] += 1
            healer["amount"] += int(fields[-5])
            healer["overheal"] += int(fields[-3])
            healer["bySpell:" + fields[9].decode()] += int(fields[-5]) - int(fields[-3])
        if event in (b"SWING_DAMAGE_LANDED", b"SPELL_DAMAGE", b"SPELL_PERIODIC_DAMAGE") and players.get(fields[5]) == 581:
            tank["hits"] += 1
            tank[event.decode()] += int(fields[-11 if fields[-1] in (b"AOE", b"ST") else -10])
        if event == b"ENCOUNTER_END":
            check(fight["durationMs"] == int(fields[-1]) and fight["success"] == bool(int(fields[-2])))
            check(len(fight["roles"]) == 2 and {x["spec"]: x for x in fight["roles"]} ==
                  {257: dict(healer, spec=257), 581: dict(tank, spec=581)})
            check(sum(v for k, v in healer.items() if k.startswith("bySpell:")) == healer["amount"] - healer["overheal"])
            totals.update(tank)
            totals.update(healer)
            totals["durationMs"] += fight["durationMs"]
            totals["success"] += int(fight["success"])
            n += 1
            fight = None
    check(n == len(expected))
    totals["encounters"] += n


def verify(directory):
    samples = []
    totals = Counter()
    for name, digest in FILES.items():
        data = (directory / name).read_bytes()
        check(hashlib.sha256(data).hexdigest() == digest)
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            member, = archive.namelist()
            with io.TextIOWrapper(archive.open(member), encoding="utf-8-sig") as src:
                try:
                    analyze(src)
                except ValueError as exc:
                    check("client" in str(exc))
                else:
                    raise ValueError("Historical fixture accepted as current")
            with io.TextIOWrapper(archive.open(member), encoding="utf-8-sig") as src:
                report = analyze(src, "12.0.5")
            check(report["client"] == "12.0.5" and report["calibration"] is False)
            with archive.open(member) as src:
                independent(src, report["encounters"], totals)
            samples.append(dict(source=SOURCE + name, sha256=digest, **report))
    check((totals["encounters"], totals["success"], totals["heals"], totals["hits"]) == (10, 7, 7154, 756))
    return dict(samples=samples, totals=totals, calibration=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    print(json.dumps(verify(args.directory), sort_keys=True, indent=2))
