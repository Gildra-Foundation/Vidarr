"""Independent static Earthen probes for Fury M70. Read Git blobs, never run combat."""

import csv
from decimal import Decimal as D
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "racial-windows"))
from audit import BUILD, REV, check, fields, read_spell

BASE = "42ba071810730d93c905ae8d074ed0c1617ae253"
HYBRID = "docs/gildra-engine/fury-rotation/hybrid"
F = "standalone/retail-formulas"
RATINGS = ["crit", "haste", "mastery", "vers"]
MINERALS = {
    # Mineral, stat, accepted prefix, spell, effect, aura misc value.
    "ruby": ("crit", "crit", 451918, 1152711, 1792),
    "emerald": ("haste", "has", 451916, 1152709, 917504),
    "onyx": ("mastery", "mas", 451920, 1152713, 33554432),
    "sapphire": ("vers", "vers", 451917, 1152710, 1879048192),
    "amber": ("stamina", "sta", 451921, 1152714, 2),
}
RULES = {
    "dbc/dbc.hpp": {336: "return 0.05"},
    "player/player.cpp": {
        1006: "earthen_mineral( RUBY )",
        1528: "dbc->all_crit_base( type, level() )",
        1532: 'get_passive_player_value( 8.0, "mastery" )',
        1539: 'base.base_armor_multiplier, "base_armor_multiplier"',
        1540: 'base.armor_multiplier, "armor_multiplier"',
        4848: "race == RACE_EARTHEN_HORDE || race == RACE_EARTHEN_ALLIANCE",
        4850: "unsigned _id = 451918",
        4861: 'make_buff<stat_buff_t>( this, "ingest_mineral", find_spell( _id ) )',
        4864: "register_on_arise_callback( this, [ ingest_buff ] { ingest_buff->trigger(); } )",
        4969: "DIMINISHING_RETURN_SECONDARY_CR_CURVE, value )",
        4974: "DIMINISHING_RETURN_SECONDARY_CR_CURVE, value * 100.0 ) / 100.0",
        5157: "double a = current.stats.armor",
        5159: "a *= composite_base_armor_multiplier()",
        5161: "a += cache.bonus_armor()",
        5165: "a *= composite_armor_multiplier()",
        5765: "m *= matching_gear_multiplier( attr )",
        5871: "util::round( v * composite_rating_multiplier( rating ), 0 )",
        11216: "util::floor( composite_attribute( a ) * composite_attribute_multiplier( a ) )",
        12068: "static_cast<int>( cache.attack_power() * composite_attack_power_multiplier() )",
        13210: 'opt_func( "earthen_mineral", parse_mineral )',
        15124: "A_MOD_RESISTANCE_PCT,",
        15133: "A_MOD_BASE_RESISTANCE_PCT,",
        15412: "it->pct *= 1.0 + pct_val",
        15452: "case A_MOD_BASE_RESISTANCE_PCT:",
        15453: "misc_type & SCHOOL_MASK_PHYSICAL",
        15542: "pct_val *= 0.01",
        16381: "util::race_mask( race ) & racial_spell.mask_race",
        16385: "spell->flags( SX_PASSIVE )",
        16386: "parse_passive_effects( spell, false, PARSE_SOURCE_RACIAL )",
        16410: "parse_passive_effects( obj.spell(), false, PARSE_SOURCE_TALENT )",
    },
    "class_modules/sc_warrior.cpp": {
        7909: "parse_all_class_passives()",
        7910: "parse_all_passive_talents()",
        8030: "base.attack_power_per_strength = 1.0",
        9172: "armored_to_the_teeth->effectN( 2 ).percent() * cache.armor()",
        9198: "parse_player_effects_t::composite_armor_multiplier()",
        9201: "reinforced_plates->effectN( 2 ).percent()",
        9215: "ar *= 1.0 + reinforced_plates_armor_mult",
        9316: "battlefield_commander->effectN( 6 ).percent()",
    },
    "player/consumable.cpp": {662: "RACE_EARTHEN_HORDE", 663: "return true"},
    "player/rating.cpp": {92: "i == RATING_MASTERY", 93: "get_mutable(i) /= 100.0"},
    "buff/buff.hpp": {494: "stat_fp_epsilon = 1e-3"},
    "buff/buff.cpp": {
        3419: "effect.average( player, std::min( MAX_LEVEL, player->level() ) )",
        3425: "effect.misc_value1() + 1",
        3438: "util::translate_all_rating_mod( effect.misc_value1() )",
        3605: "std::max( 1.0, std::fabs( buff_stat.amount ) ) * stacks",
        3614: "std::trunc( _val + stat_fp_epsilon )",
        3620: "player->stat_gain( buff_stat.stat, delta, stat_gain",
    },
    "util/util.cpp": {
        1973: "PLAYER_SPECIAL_SCALE: return 14",
        2020: "RACE_EARTHEN_ALLIANCE:    return 19",
        2021: "RACE_EARTHEN_HORDE:       return 18",
        2035: "1 << ( id - 1 )",
        2154: "case 84: return RACE_EARTHEN_HORDE",
        2155: "case 85: return RACE_EARTHEN_ALLIANCE",
        2249: "std::find( stats.begin(), stats.end(), stat ) == stats.end()",
    },
    "dbc/spell_data.cpp": {
        334: "std::min( level, _spell->max_scaling_level() )",
        339: "_m_coeff * p->dbc->spell_scaling( scale, level )",
    },
    "dbc/sc_const_data.cpp": {
        1218: "__spell_scaling[ class_id ][ level - 1 ]",
        1281: "__combat_ratings[ combat_rating_id ][ level - 1 ] * 100.0",
    },
    "sc_enums.hpp": {
        81: "DIMINISHING_RETURN_SECONDARY_CR_CURVE  = 21024u",
        270: "PLAYER_SPECIAL_SCALE   = -1",
        895: "STAT_NONE = 0",
        898: "STAT_STAMINA,",
    },
}


def sources(read):
    for name, rules in RULES.items():
        lines = read(name)
        for n, needle in rules.items():
            check(needle in lines[n - 1], True, f"{name}:{n} {needle}")
    player = read("player/player.cpp")
    parser = "\n".join(player[674:706])
    switch = "\n".join(player[4851:4859])
    spells = read("dbc/generated/sc_spell_data.inc")
    check(spells[0].split()[-1], BUILD, "build")
    catalog = read("dbc/generated/racial_spells.inc")
    names = {
        int(fields(line)[2]): line.split('"')[1] for line in catalog if "0x0000000000060000" in line
    }
    check(sorted(names), [436339, 436340, 436341, 436344, 448924, 461063], "racial catalog")
    for line in catalog:
        if "0x0000000000060000" in line:
            check(int(fields(line)[1], 16) & 1, 1, "Warrior")
    for sid, n, effect, aura, val in [
        (436340, 23192, 69152, 142, 10),
        (436341, 23193, 69153, 4, 0),
    ]:
        row = read_spell(spells, n, sid, effect)
        e = row["effects"][0]
        check(int(spells[n - 1].split("{")[2].split(",")[0]) & 64, 64, "passive")
        check(
            (row["name"], e["type"], e["aura"], D(e["base"])), (names[sid], 6, aura, val), "racial"
        )
    check(fields(spells[69151])[16], "1", "physical")
    enum = "\n".join(read("dbc/data_enums.hh"))
    minerals = []
    for name, (stat, prefix, sid, eid, misc) in MINERALS.items():
        check(
            f'override_str, "{name}" ) || util::str_prefix_ci( override_str, "{prefix}" )'
            in parser,
            True,
            name,
        )
        if name != "ruby":
            check(
                bool(re.search(rf"case player_t::{name.upper()}:\s+_id = {sid};", switch)),
                True,
                name,
            )
        k = sorted(value[2] for value in MINERALS.values()).index(sid)
        row = read_spell(spells, 24649 + k, sid, 71767 + k)
        e = row["effects"][0]
        check((row["duration_ms"], row["scaling_limits"]), (-1, [90, 0, 0]), name)
        check(
            (e["id"], e["index"], e["type"], e["aura"], e["scale"], D(e["coefficient"])),
            (eid, 0, 6, 29 if stat == "stamina" else 189, -1, D("0.845")),
            name,
        )
        check(int(fields(spells[e["line"] - 1])[16]), misc, name)
        if stat in RATINGS:
            masks = re.findall(rf"RATING_MOD_{stat.upper()}\w*\s*= (0x\w+)", enum)
            check(sum(int(mask, 16) for mask in masks), misc, stat)
        minerals.append(
            dict(mineral=name, stat=stat, prefix=prefix, spell=sid, effect=eid, misc=misc)
        )
    for n, sid, idx, val in [
        (36037, 86110, 0, 5),
        (61158, 382939, 1, 5),
        (61472, 384124, 1, 5),
        (61159, 382946, 0, 1),
        (63399, 392777, 0, 1),
        (67435, 424742, 5, 3),
    ]:
        row = fields(spells[n - 1])
        check((int(row[1]), int(row[2]), D(row[15])), (sid, idx, val), "talent")
    check(fields(spells[61157])[4], "101", "all armor")
    check(D(fields(spells[35783])[10]), D("1.4"), "Unshackled Fury")
    cpp = read("class_modules/apl/apl_warrior.cpp")
    check((cpp[6], cpp[150]), ("//fury_apl_start", "//fury_apl_end"), "APL")
    check(
        any("azerite_surge" in line or "quiet_contemplation" in line for line in cpp[6:151]),
        False,
        "APL",
    )
    check(sum("racial_actions" in line for line in cpp[6:151]), 1, "no automatic race loop")
    check(
        any("azerite_surge" in line or "quiet_contemplation" in line for line in player[2405:2420]),
        False,
        "race actions",
    )
    return minerals


def levels(read):
    attrs = read("dbc/sc_extra_data.inc")
    for n in (1773, 1774):
        check(
            (fields(attrs[n - 1])[0], "Earthen" in attrs[n - 1]),
            ("0", True),
            "racial strength offset",
        )
    scale = read("dbc/generated/sc_scale_data.inc")
    check(scale[317].strip(), "// Item", "stat curve")
    block = "\n".join(scale).split("__combat_ratings[][90] = {", 1)[1].split("};", 1)[0]
    terms = {}
    for name, values in re.findall(r"  // ([^\n]+)\n  \{([^}]+)\}", block):
        terms[name] = re.sub(r"//[^\n]*", "", values).replace(",", " ").split()
    out = {}
    for level, n, i, base in [(81, 336, 0, 213), (90, 337, 4, 222)]:
        item = D(fields(scale[n - 1])[i])
        raw = D("0.845") * item
        points = [
            terms[name][level - 1]
            for name in ("Crit - Melee", "Haste - Melee", "Mastery", "Versatility - Damage Done")
        ]
        out[level] = dict(
            item=str(item),
            raw=str(raw),
            mineral=int(max(1, raw) + D("0.001")),
            strength=int(fields(attrs[base - 1])[0]),
            per_point=points,
        )
    check(
        [(v["strength"], v["mineral"]) for v in out.values()],
        [(192, 34), (620, 110)],
        "level stats",
    )
    curve = [
        tuple(D(v.rstrip("f")) for v in fields(s)[2:4])
        for s in read("dbc/generated/item_scaling.inc")
        if s.startswith("  { 21024,")
    ]
    check(
        curve,
        [(0, 0), (30, 30), (40, 39), (50, 47), (60, 54), (80, 66), (100, 76), (200, 126)],
        "secondary DR",
    )
    return out, curve


def profiles(read, vid):
    inventory = list(csv.DictReader(vid("docs/gildra-engine/fury-profile-coverage.csv")))
    stock = list(csv.DictReader(vid(f"{F}/data/stock_items.tsv")[1:], delimiter="\t"))
    kits = {}
    talents = {}
    for key, path in [
        ("Elkardia", "hero.simc"),
        ("MID1", "inputs/MID1.simc"),
        ("MID2", "inputs/MID2.simc"),
    ]:
        actor = dict(line.split("=", 1) for line in vid(f"standalone/fury-poc/{path}") if line)
        level = int(actor["level"])
        ranks = {int(r["entry"]): int(r["rank"]) for r in inventory if r["profile"] == key}
        check(
            [ranks.get(s, 0) for s in (112233, 112235, 112248, 112224, 134033)],
            [2, 2, 2, 0, 0] if level == 81 else [2, 2, 2, 2, 1],
            key,
        )
        check(actor["talents"], talents.setdefault(level, actor["talents"]), "build")
        if level == 81:
            items = re.findall(
                r'\("([^"]+)", \[([0-9, ]+)\]\)', "\n".join(vid(f"{F}/fury/elkardia.rs"))
            )
            rows = {
                name.split("=", 1)[0]: (name.split("=", 1)[1], [*map(int, stats.split(",")), 0])
                for name, stats in items
            }
        else:
            columns = ("Str", "Armor", "Crit", "Haste", "Mastery", "Vers", "BonusArmor")
            rows = {
                r["slot"]: (r["encoded"], [int(r[col]) for col in columns])
                for r in stock
                if r["profile"] == actor["warrior"].strip('"') and r["spec"] == "72"
            }
        ids = {}
        for slot, (encoded, stats) in rows.items():
            check(encoded, actor[slot], f"{key}/{slot}")
            ids[slot] = int(re.search(r",id=(\d+)", encoded)[1])
        total = [sum(col) for col in zip(*(v for _, v in rows.values()), strict=True)]
        kits[key] = dict(level=level, race=actor["race"], stats=total, slots=ids)
    market = json.loads("\n".join(vid(f"{HYBRID}/independent-gear/scan.json")))
    for record in (r for group in market for r in group if "key" in r):
        key = record["key"]
        level = record["level"]
        race = "tauren" if key.startswith("us") else "dwarf" if key.endswith("b") else "human"
        name = f"Independent-{level}-{race}.simc"
        actor = dict(
            line.split("=", 1) for line in vid(f"{HYBRID}/independent-market/inputs/{name}") if line
        )
        check(
            (actor["talents"], actor["race"], int(actor["level"])),
            (talents[level], race, level),
            name,
        )
        proof = {slot: p["source"] for slot, p in record["proof"].items()}
        ids = {}
        for slot, s in proof.items():
            ref = s["key"]
            check(actor[slot], f"variant/{ref['snapshot']}/{ref['realm']}/{ref['lot']}", key)
            ids[slot] = s["item"]["id"]
        total = [
            sum(col) for col in zip(*(s["plain"]["stats"] for s in proof.values()), strict=True)
        ]
        check(total, record["kit"]["stats"], key)
        kits[key] = dict(level=level, race=race, stats=total + [0], slots=ids)
    check(len(kits), 9, "kits")
    all_ids = {i for k in kits.values() for i in k["slots"].values()}
    check(len(all_ids), 98, "item IDs")
    items = {}
    for n, line in enumerate(read("dbc/generated/item_data.inc"), 1):
        m = re.match(r'^  \{ ".*", +(\d+),', line)
        if not m or int(m[1]) not in all_ids:
            continue
        row = fields(line[m.start(1) :])
        check(int(row[18], 16) & 1, 1, f"Warrior {n}")
        check(int(row[19], 16) & 0x60000, 0x60000, f"both races {n}")
        check(int(row[2], 16) & 3, 0, f"faction {n}")
        items[int(m[1])] = (n, int(row[10]), int(row[11]))
    check(set(items), all_ids, "M70 catalog")
    for key, kit in kits.items():
        check(len(kit["slots"]), 16, key)
        for slot in ("head", "shoulders", "chest", "waist", "legs", "feet", "wrists", "hands"):
            check(items[kit["slots"][slot]][1:], (4, 4), f"{key}/{slot} plate")
    return kits, {k: v[0] for k, v in sorted(items.items())}


def convert(raw, per, curve):
    value = D(raw) / D(per)
    for (x, y), (end, limit) in zip(curve, curve[1:]):
        if value <= end:
            return y + (value - x) * (limit - y) / (end - x)
    return curve[-1][1]


def projection(kit, level, mineral, curve):
    s, armor, *ratings, bonus = kit["stats"]
    stat = MINERALS[mineral][0]
    if stat in RATINGS:
        ratings[RATINGS.index(stat)] += level["mineral"]
    crit, haste, mastery, vers = [
        convert(v, p, curve) for v, p in zip(ratings, level["per_point"], strict=True)
    ]
    plates = D("1.10")
    armored = (armor * D("1.10") + bonus) * (plates * plates)
    strength = int((s + level["strength"] + armored * D("0.10")) * D("1.05"))
    mid = kit["level"] == 90
    ap = int(strength * (D("1.03") if mid else 1))
    crit = D("0.07") + crit / 100
    haste = 1 / ((1 + haste / 100) * (D("1.02") if mid else 1))
    mastery += 8
    return [
        *ratings,
        armored,
        strength,
        ap,
        *(f"{v:.15f}" for v in (crit, haste, mastery, mastery * D("0.014"), vers / 100)),
    ]


def main(mirror, out):
    hashes = {}

    def lines(root, rev, path):
        blob = subprocess.check_output(["git", "-C", root, "show", f"{rev}:{path}"])
        hashes[path] = sha256(blob).hexdigest()
        return blob.decode().splitlines()

    def read(name):
        return lines(mirror, REV, "engine/" + name)

    def vid(name):
        return lines(".", BASE, name)

    apl = [r for r in csv.DictReader(vid(f"{F}/apl.tsv"), delimiter="\t") if r["spec"] == "72"]
    check(
        len(apl) > 60
        and not any(r["action"] in ("azerite_surge", "quiet_contemplation") for r in apl),
        True,
        "Fury APL",
    )
    minerals = sources(read)
    stats, curve = levels(read)
    kits, item_lines = profiles(read, vid)
    rows = []
    for key, kit in kits.items():
        for name in MINERALS:
            rows.append(
                [key, kit["level"], name, *projection(kit, stats[kit["level"]], name, curve)]
            )
    check(
        [tuple(r[7:10]) for r in rows[:15:5]],
        [(D("537.724"), 548, 548), (D("2514.985"), 2348, 2418), (D("3459.995"), 3220, 3316)],
        "control values",
    )
    paths = (
        subprocess.check_output(["git", "ls-tree", "-r", "--name-only", BASE]).decode().splitlines()
    )
    exports = [p for p in paths if p.endswith(".simc")]
    native = [
        p
        for p in exports
        if any(
            re.match(r"(?i)\s*(race\s*=\s*['\"]?earthen|earthen_mineral\s*=)", line)
            for line in vid(p)
        )
    ]
    check((len(exports), native), (30, []), "archived .simc")
    report = dict(
        vidarr=BASE,
        m70=REV,
        build=BUILD,
        minerals=minerals,
        levels=stats,
        kits=kits,
        item_lines=item_lines,
        archives=len(exports),
        native=native,
        anchors=sum(map(len, RULES.values())),
        sha256=hashes,
    )
    out.mkdir(exist_ok=True, parents=True)
    (out / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    with (out / "probes.csv").open("w") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(
            "profile level mineral raw_crit raw_haste raw_mastery raw_vers armor strength ap crit attack_haste mastery_points mastery damage_versatility".split()
        )
        writer.writerows(rows)


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]))
