"""Static M70 and Vidarr source comparison. No executable combat inputs."""

import csv
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

M70 = "18428cd3902412abc8ee274d19567d603e674e66"
VIDARR = "b0d392f1c92b3ad8effc00adcb687b3061c99245"
DYNAMIC = "fury/rotation/hybrid/horizon/slayer/dynamic/"
GROUPS = (
    ("both", "opening", "charge", [126664]),
    ("both", "direct", "../fury", [23881, 335096, 96103, 85384, 335098, 335100]),
    ("both", "direct", "execute", [280849, 163558]),
    ("both", "direct", "rampage", [184707, 184709, 201364, 201363]),
    ("both", "direct", "odyn", [385060, 385061, 385062, 385061]),
    ("both", "periodic", "odyn", [385060]),
    ("both", "periodic", "bloodbath", [113344, 262115]),
    ("both", "periodic", "cold_steel", [385042]),
    ("both", "periodic", "rotation/rend", [388539]),
    ("slayer", "direct", "whirlwind", [199667, 44949, 199852, 199851]),
    ("slayer", "tick", "bladestorm", [50622, 95738]),
    ("slayer", "direct", "storm_bolt", [107570]),
    ("slayer", "background", "dominance", [445579]),
    ("slayer", "background", "reap", [446005]),
    ("thane", "direct", "thunder", [6343, 435222]),
    ("thane", "background", "thunder", [435791]),
    ("excluded", "secondary_only", "", [460670]),
    ("excluded", "absent_apl", "", [260364]),
    ("excluded", "protection", "", [1300690]),
)
ANCHORS = {
    "dbc/data_enums.hh": {
        1119: "A_MOD_DAMAGE_PERCENT_DONE = 79",
        1856: "6u",
        1887: "221u",
        1899: "312u",
    },
    "dbc/generated/racial_spells.inc": {157: "255665"},
    "dbc/sc_const_data.cpp": {
        893: "SCHOOL_PHYSICAL",
        896: "SCHOOL_NATURE",
        903: "SCHOOL_STORMSTRIKE",
        976: "get_school_mask( s ) & mask2",
    },
    "class_modules/sc_warrior.cpp": {
        1984: "SCHOOL_PHYSICAL",
        2329: "460670",
        2334: "secondary_targets_only",
        2347: "background = true",
        2383: "burst_of_power",
        2386: "avatar_of_the_storm",
        3949: "435222",
        4033: "lightning_strike->execute()",
        4039: "lightning_strike->execute()",
        4168: "lightning_strike->execute()",
        4574: "lightning_strike->execute()",
        5049: "lightning_strike->execute()",
        5215: "lightning_strike->execute()",
        7524: "435791",
        7909: "parse_all_class_passives()",
    },
    "player/player.cpp": {
        1547: "damage_multiplier",
        5547: "current.damage_multiplier[ school ]",
        15225: "MISC_BITMAP_SCHOOL",
        15321: "* it->pct",
        15412: "it->pct *= 1.0 + pct_val",
        15488: "A_MOD_DAMAGE_PERCENT_DONE",
        15542: "pct_val *= 0.01",
        15693: "misc_type & dbc::get_school_mask",
        16381: "racial_spell.mask_race",
        16385: "SX_PASSIVE",
        16386: "PARSE_SOURCE_RACIAL",
    },
    "action/action.cpp": {
        646: "spell_data.get_school_type()",
        991: "dbc::is_school",
        1679: "== SCHOOL_PHYSICAL",
        2739: "STATE_MUL_PLAYER_DAM",
        2757: "STATE_MUL_PLAYER_DAM",
        2885: "set_school( get_school() )",
        4346: "composite_player_multiplier",
        4968: "cache.player_multiplier",
        4969: "tmp > player_school_multiplier",
    },
    "action/action_state.hpp": {
        92: "* player_multiplier *",
        98: "* player_multiplier *",
    },
}
RUST = {
    "fury/thunder.rs": {
        11: "6343",
        12: "435222",
        13: "435791",
        183: "fn thunder_hit",
        289: "self.lightning_law",
        344: "self.thunder_hit(BOLT",
        390: "self.thunder_hit(CLAP",
        495: "self.thunder_hit(BLAST",
    },
    "fury/rotation.rs": {
        747: "b.lightning.damage",
        777: "e.lightning_damage + proc.damage",
        1363: "ThunderBlast",
        1370: "effect.lightning_damage",
        1379: "ExtraBoltDps",
    },
    DYNAMIC
    + "step.rs": {
        206: "(bolt.chance + f64::from(forced)) * bolt.damage",
        599: "r.clap = c.damage * m.physical",
        605: "r.blast = b.damage",
        663: "r.bolt = bolt.with_overwhelmed",
    },
    DYNAMIC
    + "step/storm.rs": {
        24: "avatar_weights(e.bolts",
        26: "trigger_probability(e.bolts)",
    },
    "fury/rotation/hybrid/horizon/solve.rs": {
        228: "lightning_dps:",
        230: "blast_dps:",
        776: "sample.damage += sample.lightning * (q - 1.)",
    },
    "fury/equipped.rs": {
        222: "f64::from(base.strength)",
        227: "(plate * self.berserk_factor(stacks)?)",
    },
}


def need(ok, message):
    if not ok:
        raise ValueError(message)


def multiplier(mask, physical=1, nature=1):
    before = max(physical if mask & 1 else 0, nature if mask & 126 else 0)
    after = max(physical if mask & 1 else 0, 1.01 * nature if mask & 126 else 0)
    return after / before


def main(root, mirror, out):
    out.mkdir()
    hashes = {}
    cache = {}

    def read(name, reference=False):
        key = ("engine/" if reference else "standalone/retail-formulas/") + name
        if key not in cache:
            repo, rev = (mirror, M70) if reference else (root, VIDARR)
            raw = subprocess.check_output(["git", "-C", repo, "show", f"{rev}:{key}"])
            hashes[key] = hashlib.sha256(raw).hexdigest()
            cache[key] = raw.decode().splitlines()
        return cache[key]

    for reference, anchors in [(True, ANCHORS), (False, RUST)]:
        for path, checks in anchors.items():
            lines = read(path, reference)
            for i, pattern in checks.items():
                need(pattern in lines[i - 1], (path, i, lines[i - 1]))
    apl = [r.split("\t") for r in read("apl.tsv") if r.startswith("72\t")]
    need(all(r[4] != "arcane_pulse" for r in apl), "unexpected active")
    for action, listname in (
        ("thunder_clap", "thane"),
        ("thunder_blast", "thane"),
        ("storm_bolt", "slayer"),
        ("whirlwind", "slayer"),
    ):
        need(
            {r[2] for r in apl if r[4] == action and r[2] in ("thane", "slayer")}
            == {listname},
            action,
        )
    data = read("dbc/generated/sc_spell_data.inc", True)
    fields = lambda text: [s.strip(' {"') for s in text.split(",")]
    spells = {}
    for i, line in enumerate(data, 1):
        m = re.match(r'\s*\{ "([^"]+)"\s*,\s*(\d+),\s*(\d+),', line)
        if m:
            spells[int(m[2])] = (i, m[1], int(m[3]))

    def flag(id, bit):
        attrs = data[spells[id][0] - 1].split("{")[2].split("}")[0].split(",")
        return bool(int(attrs[bit // 32]) & (1 << (bit % 32)))

    ef = fields(data[47738])
    need(
        ef[:5] == ["477712", "255665", "0", "6", "79"]
        and (float(ef[15]), int(ef[16])) == (1.0, 126),
        "effect",
    )
    need(flag(255665, 6), "passive")
    racial = fields(data[spells[255665][0] - 1])
    need(int(racial[6], 16) == 1 << 26 and int(racial[7], 16) & 1, "eligibility")
    strength = read("dbc/sc_extra_data.inc", True)
    delta = int(fields(strength[1781])[0])
    need("Nightborne" in strength[1781] and delta == -2, "strength delta")
    need(
        [int(fields(strength[i - 1])[0]) + delta for i in [213, 222]] == [190, 618],
        "base strength",
    )
    # Disallow a new school-specific direct passive in the selected talent set.
    eligible = {137047, 137050, 76856, 184362, 107574, 255665}
    for line in read("talents.tsv"):
        r = line.split("\t")
        if "72" in r[4].split(","):
            eligible.add(int(r[1]))
    auras = []
    for i, line in enumerate(data, 1):
        m = re.match(r"\s*\{\s*\d+,\s*(\d+),\s*\d+,\s*6,\s*79,", line)
        if m and int(m[1]) in eligible:
            r = fields(line)
            auras.append((i, int(r[1]), float(r[15]), int(r[16])))
    need(auras == [(47739, 255665, 1, 126), (61877, 386208, -10, 127)], auras)
    ids = set()
    with (out / "schools.csv").open("x", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(
            "branch role id name line mask no_player_mult factor rust".split()
        )
        for branch, role, module, spells_in_order in GROUPS:
            source = (
                ("fury.rs" if module == "../fury" else f"fury/{module}.rs")
                if module
                else ""
            )
            for id in spells_in_order:
                line, name, mask = spells[id]
                if source:
                    need(
                        any(re.search(rf"\b{id}\b", s) for s in read(source)),
                        (source, id),
                    )
                disabled = flag(id, 221) or flag(id, 312)
                value = 1 if disabled else multiplier(mask)
                if branch != "excluded" and value > 1:
                    ids.add(id)
                writer.writerow(
                    (branch, role, id, name, line, mask, int(disabled), value, source)
                )
    need(ids == {435791, 435222}, "active bonuses")
    (out / "sources.json").write_text(
        json.dumps(dict(m70=M70, vidarr=VIDARR, sha256=hashes), indent=2) + "\n"
    )


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
