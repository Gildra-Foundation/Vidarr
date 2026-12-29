"""Audit the local M70 racial table. No external program or simulator runs."""

import csv
import json
from pathlib import Path
import re
import sys

from rating_data import attributes

src = Path(sys.argv[1])
races = {1: "human", 3: "dwarf", 10: "blood_elf", 24: "pandaren"}
races.update({6: "tauren", 9: "goblin", 22: "worgen", 28: "highmountain_tauren"})
mapping = (
    (src.parents[1] / "util/util.cpp")
    .read_text()
    .split("unsigned util::race_id( race_e race )", 1)[1]
    .split("// race_mask ", 1)[0]
)
labels = {
    int(i): name.lower()
    for name, i in re.findall(r"case RACE_(\w+):\s+return (\d+);", mapping)
}
assert {i: labels[i] for i in races} == races
assert set(labels) == set(range(1, 33)) - {23}
offsets = {1: 0, 3: 2, 6: 2, 9: -3, 10: -3, 22: 2, 24: 0, 28: 1}
for level, base in [(81, 192), (90, 620)]:
    data = attributes(src, level)
    assert data["classes"][1][0] == base
    assert {i: data["races"][i][0] for i in races} == offsets
active = {59752, 20594, 69179, 107079}
utility = {458619, 92682, 20596, 28877, 822, 107076, 107073, 107074}
covered = {20598: "ratings", 59224: "critical_damage", 154742: "critical_chance"}
active.update({20549, 69041, 69070, 68992, 255654})
utility.update(
    {
        20552,
        20550,
        20551,
        69044,
        69045,
        69046,
        68976,
        94293,
        406087,
        406096,
        68978,
        87840,
        68996,
        255655,
        255659,
        255656,
    }
)
covered.update(
    {
        154743: "critical_damage",
        68975: "critical_chance",
        69042: "haste",
        255658: "versatility",
    }
)
query = {
    71771: (68975, 290, 1, 127),
    254405: (154743, 163, 2, 127),
    71798: (69042, 193, 1, 0),
    477705: (255658, 471, 1, 0),
    # Effect ID -> (spell, aura subtype, base value, miscellaneous mask/type).
    214749: (154742, 290, 1, 127),
    257022: (59224, 163, 2, 127),
    11597: (20598, 405, 2, 1913521920),
    117661: (107072, 0, 100, 0),
    71863: (69179, 0, 150, 1),
}
with Path("apl.tsv").open() as source:
    actions = {
        v["action"] for v in csv.DictReader(source, delimiter="\t") if v["spec"] == "72"
    }
assert actions and actions.isdisjoint(
    {
        "arcane_torrent",
        "stoneform",
        "quaking_palm",
        "will_to_survive",
        "war_stomp",
        "rocket_barrage",
        "rocket_jump",
        "darkflight",
        "bull_rush",
    }
)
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
        if spell in covered:
            assert (int(fields[2]), int(fields[3])) == (
                (1, 202) if values[0] == 163 else (0, 6)
            )
        assert (spell, *values) == query[effect] and spell not in effects
        effects[spell] = (effect, *values)
assert len(effects) == len(query)

seen = set()
blocked = []
out = csv.writer(sys.stdout, lineterminator="\n")
out.writerow(("race", "spell", "name", "scope", "effect", "aura", "base", "misc"))
rows = re.findall(r'\{\s*(0x\w+),\s*(0x\w+),\s*(\d+),\s*"([^"]+)"', table)
assert len(rows) == 181
for race_mask, cls, sid, name in rows:
    if int(cls, 16) != 0 and not int(cls, 16) & 1:
        continue
    for race in range(1, 65):
        if not int(race_mask, 16) & (1 << (race - 1)):
            continue
        if race not in races:
            blocked.append((race, labels[race], sid, name))
            continue
        label = races[race]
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
assert {i for i, *_ in blocked} == labels.keys() - races.keys()
assert seen == utility | active | covered.keys() | {107072}
with Path(sys.argv[2]).open("x") as target:
    writer = csv.writer(target, lineterminator="\n")
    writer.writerow(("id", "race", "spell", "name"))
    writer.writerows(sorted(blocked))
