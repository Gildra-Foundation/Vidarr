"""Read-only M70 source audit. Requires Python 3.11+, Git and a local source mirror."""

import csv
import hashlib
import json
import subprocess
import sys
from decimal import Decimal
from pathlib import Path

REV = "18428cd3902412abc8ee274d19567d603e674e66"
BUILD = "12.1.0.69587"
APL = Path("standalone/retail-formulas/apl.tsv")


def check(got, expected, message):
    if got != expected:
        raise ValueError(f"{message}: {got!r} != {expected!r}")


def fields(line):
    return [s.strip(' {"') for s in line.split(",")]


def read_apl(rows, cpp):
    result = []
    for line, src in (
        (28, 39),
        (29, 40),
        (37, 48),
        (38, 49),
        (42, 53),
        (44, 55),
        (47, 58),
        (85, 96),
        (86, 97),
    ):
        (row,) = [
            row for row in rows if row["spec"] == "72" and int(row["line"]) == line
        ]
        options = row["options"]
        body = row["action"] + ("" if options == "-" else "," + options)
        owner = "default_" if row["list"] == "default" else row["list"]
        check(
            cpp[src - 1].strip(),
            f'{owner}->add_action( "{body}" );',
            f"Fury APL line {line}",
        )
        result.append([line, src, row["list"], body])
    return result


def read_effect(data, line, spell):
    row = fields(data[line - 1])
    check(int(row[1]), spell, f"effect owner L{line}")
    return dict(
        line=line,
        id=int(row[0]),
        index=int(row[2]),
        type=int(row[3]),
        aura=int(row[4]),
        scale=int(row[5]),
        flags=int(row[6], 16),
        coefficient=row[7],
        ap=row[11],
        period_ms=int(row[12]),
        base=row[15],
    )


def read_spell(data, line, spell, *effect_lines):
    text = data[line - 1]
    row = fields(text)
    check(int(row[1]), spell, f"spell L{line}")
    attrs = [int(x) for x in text.split("{")[2].split("}")[0].split(",")]
    flags = [
        bit for bit in (169, 173, 273, 278) if attrs[bit // 32] & (1 << (bit % 32))
    ]
    return dict(
        line=line,
        id=spell,
        name=row[0],
        race=row[6],
        classes=row[7],
        cooldown_ms=int(row[16]),
        gcd_ms=int(row[17]),
        duration_ms=int(row[28]),
        scaling_limits=[int(n) for n in row[8:11]],
        tick_flags=flags,
        effects=[read_effect(data, n, spell) for n in effect_lines],
    )


def level_stats(scale, base, orc):
    check(scale[317].strip(), "// Item", "spell scaling row")
    check([effect["aura"] for effect in orc["effects"]], [99, 124], "AP/RAP")
    coefficient = Decimal(orc["effects"][0]["coefficient"])
    for effect in orc["effects"]:
        check(
            (effect["scale"], Decimal(effect["coefficient"])),
            (-1, coefficient),
            "AP scaling",
        )
    result = []
    for level, scale_line, idx, warrior_line in ((81, 336, 0, 213), (90, 337, 4, 222)):
        item = Decimal(fields(scale[scale_line - 1])[idx])
        raw = coefficient * item
        ap = int(max(Decimal(1), raw) + Decimal("0.001"))
        warrior = int(fields(base[warrior_line - 1])[0])
        race = {
            label: int(fields(base[n - 1])[0])
            for label, n in (("orc", 1757), ("troll", 1763))
        }
        result.append(
            dict(
                level=level,
                warrior_line=warrior_line,
                warrior=warrior,
                race_offsets=race,
                strength={label: warrior + delta for label, delta in race.items()},
                item_line=scale_line,
                item=str(item),
                raw_ap=str(raw),
                buff_ap=ap,
            )
        )
    check([r["buff_ap"] for r in result], [52, 168], "Blood Fury")
    return result


def main(mirror):
    hashes = {}

    def read(name):
        blob = subprocess.check_output(
            ["git", "-C", mirror, "show", f"{REV}:engine/{name}"]
        )
        hashes[name] = hashlib.sha256(blob).hexdigest()
        return blob.decode().splitlines()

    with APL.open() as f:
        apl = read_apl(
            list(csv.DictReader(f, delimiter="\t")),
            read("class_modules/apl/apl_warrior.cpp"),
        )
    data = read("dbc/generated/sc_spell_data.inc")
    check(data[0].split()[-1], BUILD, "build")
    spells = [
        read_spell(data, *args)
        for args in (
            (10, 100),
            (93, 1719),
            (715, 20572, 32818, 32819),
            (958, 26297, 33169),
            (3784, 113344, 37511),
            (10734, 262115, 48165),
            (19000, 385042, 61648),
            (19002, 385060, 61657),
            (9044, 227847, 45915),
            (24085, 446035, 70808),
            (714, 20557, 32817),
            (759, 21563, 32889, 32890),
        )
    ]
    racials = read("dbc/generated/racial_spells.inc")
    for record in spells[2:4] + spells[10:]:
        matching = [
            fields(s)
            for s in racials
            if f'"{record["name"]}"' in s and int(fields(s)[1], 16) & 1
        ]
        check(
            [(x[0], x[1], int(x[2])) for x in matching],
            [(record["race"], record["classes"], record["id"])],
            "Warrior racial",
        )
    for record, cd, duration in (
        (spells[1], 90000, 12000),
        (spells[2], 120000, 15000),
        (spells[3], 180000, 12000),
    ):
        check(
            (record["cooldown_ms"], record["gcd_ms"], record["duration_ms"]),
            (cd, 0, duration),
            record["name"],
        )
        check(record["scaling_limits"], [0, 0, 0], record["name"])
    troll = spells[3]["effects"][0]
    check((troll["aura"], Decimal(troll["base"])), (193, 10), "Berserking")
    for record in spells[8:10]:
        check(record["tick_flags"], [169, 173, 273], record["name"])
    for record in spells[4:8]:
        check(record["tick_flags"], [], record["name"])
        check(record["effects"][0]["flags"] & 0x8000, 0, "compute on cast")
    levels = level_stats(
        read("dbc/generated/sc_scale_data.inc"),
        read("dbc/sc_extra_data.inc"),
        spells[2],
    )
    anchors = {
        "action/action.cpp": [
            (2780, "snapshot_flags |= STATE_AP"),
            (2806, "EX_COMPUTE_ON_CAST"),
        ],
        "action/attack.cpp": [
            (348, "time_to_hit * player->cache.auto_attack_speed() / old_swing_haste")
        ],
        "buff/buff.cpp": [
            (3453, "!has_ap"),
            (3456, "has_ap = true"),
            (3614, "std::trunc( _val + stat_fp_epsilon )"),
            (3310, "// player->adjust_global_cooldown"),
        ],
        "buff/buff.hpp": [(494, "stat_fp_epsilon = 1e-3")],
        "player/player.cpp": [
            (5107, "std::round"),
            (4340, "action->use_off_gcd"),
            (9113, "set_pct_buff_type_from_data"),
            (9139, "make_buff<stat_buff_t>"),
        ],
        "class_modules/sc_warrior.cpp": [
            (7165, "buff.recklessness->extend_duration_or_trigger()"),
            (3236, "channeled = false"),
        ],
    }
    for name in (
        "action/action.cpp",
        "action/attack.hpp",
        "action/attack.cpp",
        "action/dot.cpp",
        "buff/buff.cpp",
        "buff/buff.hpp",
        "class_modules/sc_warrior.cpp",
        "dbc/generated/trait_data.inc",
        "dbc/data_enums.hh",
        "dbc/racial_spells.cpp",
        "dbc/sc_const_data.cpp",
        "dbc/spell_data.cpp",
        "dbc/spell_data.hpp",
        "player/player.cpp",
        "sc_enums.hpp",
        "sim/cooldown.cpp",
        "sim/event_manager.cpp",
        "util/timespan.hpp",
        "util/util.cpp",
    ):
        lines = read(name)
        for n, needle in anchors.get(name, ()):
            check(needle in lines[n - 1], True, f"{name}:{n} {needle}")
    json.dump(
        dict(
            build=BUILD,
            commit=REV,
            engine_sha256=hashes,
            apl_sha256=hashlib.sha256(APL.read_bytes()).hexdigest(),
            apl_line_cpp_line_list_action=apl,
            levels=levels,
            spells=spells,
        ),
        sys.stdout,
        indent=2,
    )
    print()


if __name__ == "__main__":
    main(sys.argv[1])
