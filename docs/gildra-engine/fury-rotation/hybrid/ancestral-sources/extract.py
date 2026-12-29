"""Read M70 source blobs and the Fury APL. This audit never executes a combat model."""

import csv
import hashlib
import json
import re
import subprocess
import sys
from decimal import Decimal as D
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "racial-windows"))
import audit as base

check = base.check
STATS = ("crit", "haste", "mastery", "versatility")
ANCHORS = {
    "player/player.cpp": {
        4340: "action->use_off_gcd",
        5023: "attack_power_per_strength * cache.strength()",
        5765: "m *= matching_gear_multiplier( attr )",
        5798: "m *= 1.0 + b->check_stack_value()",
        5871: "util::round( v * composite_rating_multiplier( rating ), 0 )",
        7821: "adjust_dynamic_cooldowns()",
        7823: "adjust_auto_attack(",
        8017: "adjust_dynamic_cooldowns()",
        8019: "adjust_auto_attack(",
        9354: "spell_ids = { 274739, 274740, 274741, 274742 }",
        9370: "translate_all_rating_mod( data_->effectN( 1 ).misc_value1() ).front()",
        9383: "util::stat_value( player, std::get<stat_e>( stat ) )",
        9385: "range::sort( stat_values,",
        9386: "std::get<double>( a ) > std::get<double>( b )",
        9389: "stat_values[ rng().range( 2 ) ] )->trigger()",
        9408: "find_spell( 265226 )->effectN( 1 ).average( p ) * 3.0",
        9410: 'make_buff<stat_buff_t>( p, "fireblood", p->find_spell( 273104 ) )',
        9411: "add_stat( p->convert_hybrid_stat( STAT_STR_AGI_INT ), stat_amount )",
        11216: "util::floor( composite_attribute( a ) * composite_attribute_multiplier( a ) )",
    },
    "player/player.hpp": {
        1256: "RATING_MELEE_CRIT",
        1258: "RATING_MELEE_HASTE",
        1266: "RATING_MASTERY",
        1275: "RATING_DAMAGE_VERSATILITY",
    },
    "util/util.cpp": {
        268: "composite_melee_crit_rating()",
        271: "composite_melee_haste_rating()",
        274: "composite_mastery_rating()",
        277: "composite_damage_versatility_rating()",
        1960: "WARRIOR:      return  1",
        1973: "PLAYER_SPECIAL_SCALE: return 14",
        2012: "RACE_DARK_IRON_DWARF:     return 12",
        2013: "RACE_MAGHAR_ORC:          return 14",
        2148: "case 34: return RACE_DARK_IRON_DWARF",
        2150: "case 36: return RACE_MAGHAR_ORC",
        2249: "std::find( stats.begin(), stats.end(), stat ) == stats.end()",
        3196: "::floor( arg + 0.5 )",
        3524: "RACE_DARK_IRON_DWARF",
        3549: "RACE_MAGHAR_ORC",
    },
    "util/generic.hpp": {408: "std::sort( range::begin( r ), range::end( r ), c )"},
    "util/rng.hpp": {
        108: "std::floor( range(",
        115: "range<T>( T{}, max )",
        273: "min + real() * ( max - min )",
    },
    "class_modules/sc_warrior.cpp": {9446: "case STAT_STR_AGI_INT", 9449: "return STAT_STRENGTH"},
    "action/action.cpp": {
        372: "use_off_gcd()",
        645: "= spell_data.gcd()",
        723: "cooldown->duration = spell_data.cooldown()",
    },
    "action/parse_effects.cpp": {853: "am *= 1.0 +", 865: "rm *= 1.0 +"},
    "buff/buff.hpp": {494: "stat_fp_epsilon = 1e-3"},
    "buff/buff.cpp": {
        3419: "effect.average( player, std::min( MAX_LEVEL, player->level() ) )",
        3436: "effect.subtype() == A_MOD_RATING",
        3482: "stats.clear()",
        3605: "std::max( 1.0, std::fabs( buff_stat.amount ) ) * stacks",
        3614: "std::trunc( _val + stat_fp_epsilon )",
        3693: "player->stat_loss( buff_stat.stat, buff_stat.current_value",
    },
    "dbc/racial_spells.cpp": {
        32: "entry.mask_race & race_mask",
        49: "entry.mask_class & class_mask",
    },
    "dbc/spell_data.hpp": {462: "_category_cooldown", 469: "_category", 476: "_duration"},
    "dbc/spell_data.cpp": {339: "_m_coeff * p->dbc->spell_scaling( scale, level )"},
    "dbc/sc_const_data.cpp": {1218: "__spell_scaling[ class_id ][ level - 1 ]"},
    "sc_enums.hpp": {270: "PLAYER_SPECIAL_SCALE   = -1"},
}


def read_apl(cpp):
    with base.APL.open() as f:
        rows = [r for r in csv.DictReader(f, delimiter="\t") if r["spec"] == "72"]
    selected = []
    for line, action in ((39, "fireblood"), (40, "ancestral_call")):
        (row,) = [r for r in rows if r["action"] == action]
        check((int(row["line"]), row["list"], row["options"]), (line, "default", "-"), action)
        check(cpp[line + 10].strip(), f'default_->add_action( "{action}" );', action)
        selected.append(
            dict(line=line, source_line=line + 11, action=action, options=row["options"])
        )
    return selected


def sources(data, racials, enums):
    check(data[0].split()[-1], base.BUILD, "Retail build")
    result = []
    for line, spell, effect, duration in (
        (10893, 265221, None, 0),
        (10898, 265226, 48407, 8000),
        (11464, 273104, None, 8000),
        (11672, 274738, None, 15000),
        *((11673 + i, 274739 + i, 49472 + i, 15000) for i in range(4)),
    ):
        row = base.fields(data[line - 1])
        record = base.read_spell(data, line, spell, *([effect] if effect else []))
        record.update(category=int(row[23]), category_cd_ms=int(row[18]), charge_cd_ms=int(row[21]))
        cd = 120000 if spell in (265221, 274738) else 0
        check(
            (
                record["cooldown_ms"],
                record["gcd_ms"],
                record["duration_ms"],
                record["charge_cd_ms"],
            ),
            (cd, 0, duration, 0),
            record["name"],
        )
        check(record["scaling_limits"], [0, 0, 0], "scaling limits")
        if effect:
            e = record["effects"][0]
            e["misc"] = int(base.fields(data[effect - 1])[16])
            check(
                (e["index"], e["type"], e["aura"], e["scale"]),
                (0, 6, 29 if spell == 265226 else 189, -1),
                "effect",
            )
        result.append(record)
    for record, rid in ((result[0], 12), (result[3], 14)):
        rows = [base.fields(s) for s in racials if f'"{record["name"]}"' in s]
        check(
            [(int(r[0], 16), int(r[1], 16) & 1, int(r[2])) for r in rows],
            [(1 << (rid - 1), 1, record["id"])],
            "Warrior racial",
        )
        check((record["race"], record["classes"]), tuple(rows[0][:2]), "racial masks")
    masks = {}
    for family, value in re.findall(
        r"RATING_MOD_(CRIT|HASTE|MASTERY|VERS)\w*\s*= (0x\w+)", "\n".join(enums)
    ):
        masks[family] = masks.get(family, 0) | int(value, 16)
    for record, stat, key in zip(
        result[4:], STATS, ("CRIT", "HASTE", "MASTERY", "VERS"), strict=True
    ):
        check(record["effects"][0]["misc"], masks[key], stat)
        record["rating"] = stat
    return result


def applied(raw):
    return int(max(D(1), raw) + D("0.001"))


def levels(spells, scale, attrs):
    check(scale[317].strip(), "// Item", "scaling table")
    fire = D(spells[1]["effects"][0]["coefficient"])
    (call,) = {D(s["effects"][0]["coefficient"]) for s in spells[4:]}
    dwarf, orc = (int(base.fields(attrs[n - 1])[0]) for n in (1767, 1769))
    check((dwarf, orc), (2, 3), "racial strength")
    rows = []
    for level in range(81, 91):
        item = D(base.fields(scale[319 + (level - 1) // 5])[(level - 1) % 5])
        warrior = int(base.fields(attrs[131 + level])[0])
        strength = item * fire * 3
        rating = item * call
        rows.append(
            dict(
                level=level,
                item=str(item),
                warrior=warrior,
                dark_iron_dwarf=warrior + dwarf,
                maghar_orc=warrior + orc,
                fireblood_raw=str(strength),
                strength=applied(strength),
                ancestral_raw=str(rating),
                rating=applied(rating),
            )
        )
    check(
        [(r["strength"], r["rating"]) for r in (rows[0], rows[-1])],
        [(78, 69), (252, 224)],
        "buff amounts",
    )
    return rows


def pair(composite):
    # Return only a pair that is invariant under every ordering of equal values.
    order = sorted(range(4), key=composite.__getitem__, reverse=True)
    if composite[order[1]] == composite[order[2]]:
        return None
    return sorted(order[:2])


def probe(raw, temporary, multipliers):
    ratings = [
        int((v + t) * D(m) + D("0.5")) for v, t, m in zip(raw, temporary, multipliers, strict=True)
    ]
    indices = pair(ratings)
    return dict(
        raw=raw,
        temporary=temporary,
        multipliers=multipliers,
        composite=ratings,
        unique_pair=None if indices is None else [STATS[i] for i in indices],
    )


def main(mirror):
    hashes = {}

    def read(name):
        blob = subprocess.check_output(["git", "-C", mirror, "show", f"{base.REV}:engine/{name}"])
        hashes[name] = hashlib.sha256(blob).hexdigest()
        return blob.decode().splitlines()

    for name, anchors in ANCHORS.items():
        lines = read(name)
        for n, needle in anchors.items():
            check(needle in lines[n - 1], True, f"{name}:{n} {needle}")
    spells = sources(
        read("dbc/generated/sc_spell_data.inc"),
        read("dbc/generated/racial_spells.inc"),
        read("dbc/data_enums.hh"),
    )
    report = dict(
        build=base.BUILD,
        commit=base.REV,
        engine_sha256=hashes,
        apl_sha256=hashlib.sha256(base.APL.read_bytes()).hexdigest(),
        apl=read_apl(read("class_modules/apl/apl_warrior.cpp")),
        levels=levels(
            spells, read("dbc/generated/sc_scale_data.inc"), read("dbc/sc_extra_data.inc")
        ),
        spells=spells,
        probe_order=STATS,
        probes=[
            probe([100, 92, 80, 60], [0, 0, 0, 0], ["1"] * 4),
            probe([100, 92, 80, 60], [0, 0, 25, 0], ["1"] * 4),
            probe([100, 92, 80, 60], [0, 0, 0, 0], ["1", "1", "1.15", "1"]),
            probe([100, 100, 80, 60], [0, 0, 0, 0], ["1"] * 4),
            probe([100, 92, 80, 60], [0, 0, 0, 1], ["1", "1", "1", "1.5"]),
        ],
    )
    json.dump(report, sys.stdout, indent=2)
    print()


if __name__ == "__main__":
    main(sys.argv[1])
