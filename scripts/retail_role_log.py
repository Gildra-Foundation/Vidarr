"""Offline diagnostic for advanced Retail v22 logs. Never export player identifiers."""

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

CURRENT = "12.1.7"
TANKS = {66, 73, 250, 268, 581, 104}
HEALERS = {65, 105, 256, 257, 264, 270, 1468}
HEALS = {"SPELL_HEAL", "SPELL_PERIODIC_HEAL"}
# v22 advanced combat events have 19 extra fields after the event prefix.
# Only use the landed (target-side) copy of swings. Do not mix in support
# attribution, absorbed healing, environmental damage or damage transfers.
DAMAGE = {"SWING_DAMAGE_LANDED": 28, "SPELL_DAMAGE": 31, "SPELL_PERIODIC_DAMAGE": 31}


def number(field, minimum=0):
    if not field.isascii() or not field.isdecimal() or len(field) > 15 or int(field) < minimum:
        raise ValueError("Invalid combat log number")
    return int(field)


def analyze(lines, client=CURRENT):
    if client not in (CURRENT, "12.0.5"):
        raise ValueError("Unsupported client")
    header = f"COMBAT_LOG_VERSION,22,ADVANCED_LOG_ENABLED,1,BUILD_VERSION,{client},PROJECT_ID,1"
    seen_header = False
    fight = None
    results = []
    for line in lines:
        if len(line) > 1024 * 1024:
            raise ValueError("Oversized log record")
        if not line.strip():
            continue
        _, sep, record = line.rstrip("\r\n").partition("  ")
        if not sep or not record:
            raise ValueError("Invalid log record")
        event = record.partition(",")[0]
        if event == "COMBAT_LOG_VERSION":
            if record != header or fight:
                raise ValueError("Wrong or mixed client, format or project")
            seen_header = True
            continue
        if not seen_header:
            raise ValueError("Missing version header")
        if event == "ENCOUNTER_START":
            if fight:
                raise ValueError("Overlapping encounters")
            fields = next(csv.reader([record], strict=True))
            if len(fields) != 6:
                raise ValueError("Invalid encounter start")
            fight = (number(fields[1], 1), number(fields[3]), number(fields[4], 1))
            roster = {}
            totals = {}
            started = False
            continue
        if not fight:
            if event == "ENCOUNTER_END":
                raise ValueError("Unmatched encounter end")
            continue
        if event == "COMBATANT_INFO":
            fields = record.split(",", 26)
            if started or len(fields) != 27 or not fields[1] or fields[1] in roster:
                raise ValueError("Invalid roster")
            spec = number(fields[25], 1)
            roster[fields[1]] = spec
            if spec in TANKS | HEALERS:
                totals[fields[1]] = Counter()
            continue
        if event == "ENCOUNTER_END":
            fields = next(csv.reader([record], strict=True))
            if (len(fields) != 7 or fields[5] not in ("0", "1")
                    or (number(fields[1]), number(fields[3]), number(fields[4])) != fight
                    or len(roster) != fight[2] or not totals or not any(totals.values())):
                raise ValueError("Unmatched encounter or incomplete evidence")
            results.append(dict(encounter=fight[0], difficulty=fight[1], groupSize=fight[2],
                                success=fields[5] == "1", durationMs=number(fields[6], 1),
                                roles=[dict(spec=roster[key], **values) for key, values in totals.items()]))
            fight = None
            continue
        if event not in HEALS and event not in DAMAGE:
            continue
        started = True
        fields = next(csv.reader([record], strict=True))
        if event in HEALS:
            if len(fields) != 36:
                raise ValueError("Invalid advanced healing record")
            amount, excess = number(fields[31]), number(fields[33])
            if excess > amount:
                raise ValueError("Overhealing exceeds amount")
            if roster.get(fields[1]) in HEALERS:
                row = totals[fields[1]]
                row["heals"] += 1
                row["amount"] += amount
                row["overheal"] += excess
                row["bySpell:" + str(number(fields[9], 1))] += amount - excess
        else:
            offset = DAMAGE[event]
            if len(fields) not in (offset + 10, offset + 11):
                raise ValueError("Invalid advanced damage record")
            if roster.get(fields[5]) in TANKS:
                row = totals[fields[5]]
                row["hits"] += 1
                row[event] += number(fields[offset])
    if fight or not results:
        raise ValueError("No complete encounter set")
    return dict(client=client, format=22, calibration=False, encounters=results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path)
    parser.add_argument("--historical-12-0-5", action="store_true")
    args = parser.parse_args()
    try:
        with args.log.open(encoding="utf-8-sig") as src:
            result = analyze(src, "12.0.5" if args.historical_12_0_5 else CURRENT)
    except (ValueError, csv.Error, OSError):
        parser.exit(1, "Rejected combat log. Check build, advanced logging and encounter boundaries.\n")
    print(json.dumps(result, indent=2, sort_keys=True))
