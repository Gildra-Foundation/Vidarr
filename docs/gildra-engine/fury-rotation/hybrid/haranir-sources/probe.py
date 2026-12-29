"""Audit static Fury/Haranir inputs at two Git revisions. No engine execution."""

import csv
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys

VIDARR = "42ba071810730d93c905ae8d074ed0c1617ae253"
M70 = "18428cd3902412abc8ee274d19567d603e674e66"
HYBRID = "docs/gildra-engine/fury-rotation/hybrid/"
FORMULAS = "standalone/retail-formulas/"
RACES = {20: ("haranir_horde", 91), 21: ("haranir_alliance", 86)}
ACTIONS = (
    "lights_judgment",
    "bag_of_tricks",
    "berserking",
    "blood_fury",
    "fireblood",
    "ancestral_call",
)


def need(test, what):
    if not test:
        raise ValueError(what)


def expected(
    target, chance, bonus=1.0, miss=0.0, *, mask=16393, crit=1.01, versus=1.01
):
    """Reward per noncritical hit amount. Miss is the white table's first row."""
    if not 1 <= target <= 15:
        raise ValueError("creature type")
    factor = versus if mask & (1 << (target - 1)) else 1.0
    p = min(chance, 1.0 - miss)
    return factor * (1.0 - miss + p * (2.0 * crit - 1.0) * bonus)


def table(out, filename, columns, rows):
    with (out / filename).open("x", newline="") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(columns.split())
        writer.writerows(rows)


def run(vidarr, m70, out):
    out.mkdir()
    manifest = {"Vidarr": VIDARR, "M70": M70, "sha256": {}}

    def read(path, checks=None):
        root, rev = (m70, M70) if path.startswith("engine/") else (vidarr, VIDARR)
        data = subprocess.check_output(["git", "-C", root, "show", f"{rev}:{path}"])
        manifest["sha256"][path] = sha256(data).hexdigest()
        lines = data.decode().splitlines()
        for line, part in (checks or {}).items():
            need(part in lines[line - 1], (path, line, part))
        return lines

    def engine(path, checks=None):
        return read("engine/" + path, checks)

    # The IDs for equipment masks and the enemy creature ordinal are unrelated.
    util = engine("util/util.cpp")
    stats = engine("dbc/sc_extra_data.inc")
    base = lambda n: int(stats[n - 1].split("{")[1].split(",")[0])
    need(
        [base(n) for n in (213, 222, 1758, 1779)] == [192, 620, 2, 0],
        "strength controls",
    )
    for number, (name, client) in RACES.items():
        key = "RACE_" + name.upper()
        for suffix in (str(number), f'"{name}"'):
            need(
                any(f"case {key}:" in s and f"return {suffix};" in s for s in util), key
            )
        need(any(f"case {client}: return {key};" in s for s in util), client)
        need("Haranir" in stats[1754 + number] and base(1755 + number) == 0, number)
    races = engine("dbc/generated/racial_spells.inc")
    racial = {}
    for line in races:
        match = re.match(r'\s*\{ (0x\w+), (0x\w+), (\d+), "([^"]+)"', line)
        if (
            match
            and int(match[1], 16) & 0x180000
            and (not int(match[2], 16) or int(match[2], 16) & 1)
        ):
            need(int(match[1], 16) == 0x180000, "race mask")
            racial[int(match[3])] = match[4]
    need(set(racial) == {1238623, 1238648, 1260715, 1238686, 1238677, 1237885}, racial)
    engine(
        "dbc/generated/spelltext_data.inc",
        {
            26146: "1237885",
            26168: "critical strike damage",
            26169: "Herbalism",
            26171: "Aberrations, Beasts, and Elementals",
            26173: "teleport",
            27356: "1238686",
        },
    )
    engine(
        "dbc/data_enums.hh",
        {
            681: "E_SCHOOL_DAMAGE = 2",
            685: "E_APPLY_AURA = 6",
            1043: "A_PERIODIC_DAMAGE = 3",
            1090: "A_MOD_CRITICAL_HEALING_AMOUNT = 50",
            1093: "A_PERIODIC_LEECH = 53",
            1203: "A_MOD_CRIT_DAMAGE_MULTIPLIER = 163",
            1208: "A_MOD_DAMAGE_DONE_VERSUS = 168",
            1486: "A_MOD_EXP_FROM_CREATURE_TYPE = 447",
            1856: "6u",
            1870: "93u",
            1887: "221u",
            1893: "265u",
            1899: "312u",
        },
    )
    engine(
        "player/player.cpp",
        {
            1551: '"crit_damage_multiplier", -1',
            1621: "0.075",
            1651: "0.03",
            2417: '"thorn_bloom"',
            5578: "t->race - 1",
            5580: "1.0 +",
            5669: "current.crit_damage_multiplier",
            14885: "A_MOD_DAMAGE_DONE_VERSUS",
            14902: "effect.misc_value1(), effect.percent()",
            15134: "A_MOD_CRIT_DAMAGE_MULTIPLIER",
            15224: "MISC_BITMAP_SCHOOL",
            15412: "it->pct *= 1.0 + pct_val",
            15491: "A_MOD_CRIT_DAMAGE_MULTIPLIER",
            15542: "pct_val *= 0.01",
            15680: "0x7F",
            15683: "id_type, -1",
            16381: "racial_spell.mask_race",
            16382: "!racial_spell.mask_class",
            16385: "SX_PASSIVE",
            16386: "PARSE_SOURCE_RACIAL",
            16395: "Subterranean Predator",
            16396: "register_creature_type_buff( nullptr, sub_pred )",
        },
    )
    engine(
        "action/action.cpp",
        {
            669: "SX_TICK_MAY_CRIT",
            693: "SX_CANNOT_CRIT",
            1399: "composite_player_critical_multiplier",
            1409: "( ( 1.0 + base_bonus ) * damage_from_crit_multiplier - 1.0 ) * bonus_mult",
            1473: "calculate_crit_damage_bonus",
            1643: "total_crit_bonus",
            1644: "1.0 + state->result_crit_bonus",
            2069: "tick_may_crit",
            2733: "STATE_MUL_VERSUS",
            2739: "STATE_MUL_VERSUS",
            2757: "STATE_MUL_VERSUS",
            4349: "composite_versus_multiplier",
            4481: "calculate_crit_damage_bonus",
            5037: "composite_player_critical_damage_multiplier",
            5038: "tmp > player_critical_multiplier",
        },
    )
    engine(
        "action/action_state.hpp",
        {92: "* versus_multiplier *", 98: "* versus_multiplier *"},
    )
    engine(
        "action/attack.cpp",
        {
            26: "base_crit_bonus = 1.0",
            94: "0.015",
            101: "miss -= hit",
            211: "total += miss_chance",
            251: "total += crit_chance",
            253: "total = limit",
            286: "!special",
            311: "special && may_crit",
            429: "delta_level > 3",
        },
    )
    engine(
        "class_modules/sc_warrior.cpp",
        {
            1034: "ab::may_crit = true",
            1985: "may_crit",
            1992: "false",
            1996: "weapon_multiplier = 1.0",
            1999: "base_hit -= 0.19",
            2075: "focus_in_chaos",
            2077: "return 1.0",
            2143: "WARRIOR_FURY",
            2146: "SLOT_OFF_HAND",
            2148: "0.5",
            2267: "tick_may_crit",
            2552: "tick_may_crit",
            3803: "tick_may_crit",
            7909: "parse_all_class_passives",
        },
    )
    enum = engine("sc_enums.hpp", {1464: "= 200", 1469: "= 700"})
    engine(
        "sim/sim.cpp",
        {
            2510: "a_prio < b_prio",
            2781: 'tank_dummy_enemy()->create_player( this, "Fluffy_Pillow"',
            2954: "INIT_ACTOR_PROPERTIES + 5, &player_t::init_race",
            2977: "INIT_ACTOR_BASE_STATS, &player_t::init_base_stats",
        },
    )
    engine(
        "class_modules/sc_enemy.cpp",
        {
            1166: "RACE_HUMANOID",
            1210: "init_base_stats",
            1231: "race = RACE_HUMANOID",
            1271: "sim->target_race",
            2195: "new tank_dummy_enemy_t",
        },
    )
    types = [s.strip().split(",")[0][5:].lower() for s in enum[203:218]]
    need(len(types) == 15 and types[6] == "humanoid", types)

    # A globally registered action only contributes when the selected APL invokes it.
    apl = engine(
        "class_modules/apl/apl_warrior.cpp", {7: "fury_apl_start", 151: "fury_apl_end"}
    )[7:150]
    need(
        sum("racial_actions" in s for s in apl) == 1
        and "thorn_bloom" not in "".join(apl),
        "Fury APL",
    )
    need(
        tuple(row.split('"')[1].split(",")[0] for row in apl[38:44]) == ACTIONS,
        "racial order",
    )
    local = [s.split("\t") for s in read(FORMULAS + "apl.tsv") if s.startswith("72\t")]
    need(
        all(row[4] != "thorn_bloom" for row in local)
        and tuple(row[4] for row in local if 35 <= int(row[1]) <= 40) == ACTIONS,
        "export",
    )
    read(
        FORMULAS + "fury/profile.rs",
        {439: "Issue::Unsupported", 498: "Armor::RAID_81", 500: "Armor::RAID_90"},
    )
    read(
        FORMULAS + "critical.rs",
        {40: "2. * self.0 - 1.", 43: "1. + chance * self.bonus()"},
    )
    read(
        FORMULAS + "fury/auto_attacks.rs",
        {179: "stats.crit.min(1. - miss)", 243: "1. + critical.bonus()"},
    )
    read(
        FORMULAS + "fury/bloodbath.rs",
        {146: "racial_critical", 157: "critical.expected"},
    )
    profiles = []
    paths = (
        subprocess.check_output(
            ["git", "-C", vidarr, "ls-tree", "-r", "--name-only", VIDARR, "--", HYBRID]
        )
        .decode()
        .splitlines()
    )
    for path in paths:
        if path.endswith(".simc"):
            keys = dict(
                s.split("=", 1)
                for s in read(path)
                if s and not s.startswith("#") and "=" in s
            )
            need(
                keys["spec"] == "fury"
                and not any(
                    k.startswith(("target", "enemy", "tank_dummy", "fight_style"))
                    for k in keys
                ),
                path,
            )
            profiles.append(
                (path.removeprefix(HYBRID), keys["level"], keys["race"], types[6])
            )
    need(len(profiles) == 24, len(profiles))
    table(out, "profiles.csv", "profile level race default_target", profiles)

    # Keep the older inventory's repeated off-hand strikes and distinct bleed roles.
    inventory = [
        r
        for r in csv.DictReader(read(HYBRID + "nightborne-schools/schools.csv"))
        if r["branch"] != "excluded"
    ]
    wanted = {int(r["id"]) for r in inventory} | set(racial) | {59224}
    spells, effects = {}, {}
    for number, line in enumerate(engine("dbc/generated/sc_spell_data.inc"), 1):
        if "__spelleffect_id_index" in line:
            break
        m = re.match(r'\s*\{ "([^"]+)"\s*,\s*(\d+),\s*(\d+),', line)
        if m and int(m[2]) in wanted:
            fields = line.split(",")
            flags = [int(a) for a in line.split("{")[2].split("}")[0].split(",")]
            spells[int(m[2])] = (
                number,
                m[1],
                int(m[3]),
                int(fields[6], 16),
                int(fields[7], 16),
                flags,
            )
            continue
        m = re.match(r"\s*\{\s*(\d+),\s*(\d+),\s*(\d+),\s*(\d+),\s*(\d+),", line)
        if m and int(m[2]) in wanted:
            fields = line.split(",")
            effects[int(m[1])] = (
                int(m[2]),
                int(m[3]) + 1,
                int(m[4]),
                int(m[5]),
                float(fields[15]),
                int(fields[16]),
                number,
            )

    def has(spell, bit):
        return bool(spells[spell][-1][bit // 32] & (1 << (bit % 32)))

    for spell, name in racial.items():
        need(spells[spell][1] == name and spells[spell][3:5] == (0x180000, 0), name)
    need(has(1238623, 6) and has(1238677, 6) and not has(1237885, 6), "passives")
    effect_rows = {
        1235829: (1238623, 1, 6, 163, 1.0, 127),
        1235830: (1238623, 2, 6, 50, 1.0, 0),
        1235905: (1238677, 1, 6, 447, 10.0, 16393),
        1235906: (1238677, 2, 6, 168, 1.0, 16393),
        257022: (59224, 2, 202, 163, 2.0, 127),
    }
    for key, row in effect_rows.items():
        need(effects[key][:-1] == row, key)
    table(
        out,
        "effects.csv",
        "effect spell index type aura percent mask line",
        ((k, *effects[k]) for k in effect_rows),
    )
    crit = 1.0 + effects[1235829][4] / 100.0
    versus = 1.0 + effects[1235906][4] / 100.0
    mask = effects[1235906][5]
    targets = [
        (i, name, versus if mask & (1 << (i - 1)) else 1.0)
        for i, name in enumerate(types, 1)
    ]
    need(
        [name for _, name, t in targets if t != 1.0]
        == ["beast", "elemental", "aberration"],
        targets,
    )
    table(out, "targets.csv", "ordinal creature multiplier", targets)
    rewards = []
    for row in inventory:
        sid = int(row["id"])
        line, name, school, *_ = spells[sid]
        need(
            (line, name, school) == (int(row["line"]), row["name"], int(row["mask"])),
            sid,
        )
        periodic = row["role"] == "periodic"
        matches = [
            (k, e[2], e[3])
            for k, e in effects.items()
            if e[0] == sid
            and ((e[2] == 6 and e[3] in (3, 53)) if periodic else e[2] == 2)
        ]
        need(len(matches) == 1 and school & effects[1235829][5] == school, sid)
        need(
            (has(sid, 265) if periodic else not has(sid, 93))
            and not has(sid, 221)
            and not has(sid, 312),
            sid,
        )
        rewards.append(
            (
                row["branch"],
                row["role"],
                name,
                sid,
                *matches[0],
                school,
                265 if periodic else 93,
                int(periodic),
            )
        )
    need(
        len(rewards) == 34 and sum(r[1] == "periodic" for r in rewards) == 5,
        "inventory",
    )
    table(
        out,
        "rewards.csv",
        "branch role name spell effect type subtype school flag bit",
        rewards,
    )
    cases = []
    for i, name, _ in targets:
        for p in (0.0, 0.35, 0.81, 1.0):
            for bonus, miss in [(1.0, 0.0), (1.05, 0.0), (1.0, 0.19)]:
                value = expected(i, p, bonus, miss, mask=mask, crit=crit, versus=versus)
                cases.append((name, p, bonus, miss, f"{value:.8f}"))
    table(
        out,
        "control.csv",
        "target crit_chance action_bonus miss normalized_mean",
        cases,
    )
    (out / "sources.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n"
    )
    print(
        f"{len(profiles)} profiles, {len(targets)} target types, {len(rewards)} rewards, {len(cases)} normalized controls"
    )


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:]))
