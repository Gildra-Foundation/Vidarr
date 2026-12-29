"""Audit the local M70 racial table. No external program or simulator runs."""

import csv
import json
from pathlib import Path
import re
import sys


src = Path(sys.argv[1])
races = {1: "human", 3: "dwarf", 10: "blood_elf", 24: "pandaren"}
active = {59752, 20594, 69179, 107079}
utility = {458619, 92682, 20596, 28877, 822, 107076, 107073, 107074}
covered = {20598: "ratings", 59224: "critical_damage", 154742: "critical_chance"}
query = {
    # Effect ID -> (spell, aura subtype, base value, miscellaneous mask/type).
    214749: (154742, 290, 1, 127),
    257022: (59224, 163, 2, 127),
    11597: (20598, 405, 2, 1913521920),
    117661: (107072, 0, 100, 0),
    71863: (69179, 0, 150, 1),
}
with Path("apl.tsv").open() as source:
    actions = {v["action"] for v in csv.DictReader(source, delimiter="\t") if v["spec"] == "72"}
assert actions and actions.isdisjoint({"arcane_torrent", "stoneform", "quaking_palm", "will_to_survive"})
crit = json.loads(Path("data/critical_damage.json").read_text())
assert crit["revision"] == "18428cd" and crit["dwarf"] == {"spell": 59224, "percent": 2}

table = (src / "racial_spells.inc").read_text()
assert "12.1.0.69587" in table.splitlines()[0]
effects = {}
with (src / "sc_spell_data.inc").open() as data:
    for line in data:
        match = re.match(r"\s*\{\s*(\d+),", line)
        if not match or int(match[1]) not in query:
            continue
        effect = int(match[1])
        fields = line.split(",", 17)
        if len(fields) < 18 or not fields[1].strip().isdigit():
            continue
        spell = int(fields[1])
        if spell != query[effect][0]:
            continue
        values = (int(fields[4]), float(fields[15]), int(fields[16]))
        assert (spell, *values) == query[effect] and spell not in effects
        effects[spell] = (effect, *values)
assert len(effects) == len(query)

seen = set()
out = csv.writer(sys.stdout, lineterminator="\n")
out.writerow(("race", "spell", "name", "scope", "effect", "aura", "base", "misc"))
for race_mask, cls, sid, name in re.findall(
    r'\{\s*(0x\w+),\s*(0x\w+),\s*(\d+),\s*"([^"]+)"', table
):
    for race, label in races.items():
        if not (int(cls, 16) & 1 and int(race_mask, 16) & (1 << (race - 1))):
            continue
        spell = int(sid)
        assert spell not in seen
        seen.add(spell)
        if spell in utility:
            scope = "outside_target_dps"
        elif spell in active:
            scope = "not_in_fury_apl"
        elif spell == 107072:
            scope = "food_disabled"
        else:
            scope = covered[spell]
        out.writerow((label, spell, name, scope, *effects.get(spell, ("",) * 4)))
assert seen == utility | active | covered.keys() | {107072}
