"""Read the pinned Live tables and query the matching SimC executable."""

import ast
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import re
import subprocess

REVISION = "18428cd"
BUILD = "12.1.0.69587"
LEVEL = 90


def table(dbc, name, index=0):
    body = (dbc / (name + ".inc")).read_text().split("static ")[index + 1]
    result = []
    for line in body.splitlines()[1:]:
        if line.startswith("  { "):
            fields = line.split(" //")[0].strip().rstrip(",")
            result.append(ast.literal_eval(fields.replace("{", "[").replace("}", "]")))
    if len(result) != int(re.search(r", (\d+)>", body)[1]):
        raise ValueError(name)
    return result


def inventory(dbc):
    if BUILD not in (dbc / "trait_data.inc").read_text().splitlines()[0]:
        raise ValueError("Wrong DBC build")
    names = {
        k: int(v)
        for k, v in re.findall(
            r"(\w+)\s*=\s*(\d+)", (dbc / "sc_specialization_data.inc").read_text()
        )
    }
    groups = re.findall(
        r"^  \{\n([^}]+)\}", (dbc / "sc_spec_list.inc").read_text(), re.M
    )
    specs = {
        names[n]: (c, n)
        for c, g in enumerate(groups)
        if c
        for n in re.findall(r"\w+", g)
        if n != "SPEC_NONE"
    }
    talents = table(dbc, "trait_data")
    books = [
        (source, *row[:5])
        for source in ("class_spells", "specialization_spells", "rank_spells")
        for row in table(dbc, source)
        if row[0]
    ]
    books.extend(
        ("mastery", specs[s][0], s, i, 0, "") for s, i in table(dbc, "mastery_spells")
    )
    if len(specs) != 40:
        raise ValueError(specs)
    return specs, talents, books


def query(sim, ids):
    arg = "|".join(f"spell.id={i}" for i in ids)
    raw = subprocess.check_output([sim, f"spell_query={arg}@{LEVEL}"], text=True)
    if REVISION not in raw or BUILD + " Live" not in raw:
        raise ValueError("Expected Live SimC " + REVISION)
    return {
        int(re.search(r"id=(\d+)", b)[1]): b
        for b in raw.split("Name             : ")[1:]
    }


def module_links(dbc):
    # Static references are candidates for review, not proof of spec availability.
    root = dbc.parents[1] / "class_modules"
    links = {}
    for path in sorted(root.rglob("*.cpp")):
        if path.name == "sc_enemy.cpp" or "apl" in path.parts:
            continue
        code = re.sub(r"/\*.*?\*/", "", path.read_text(), flags=re.S)
        ids = set(
            map(
                int,
                re.findall(
                    r"\bfind_spell\(\s*(\d+)\s*(?:,\s*[A-Z][A-Z_0-9]*\s*)?\)",
                    re.sub("//.*", "", code),
                ),
            )
        )
        if ids:
            links[str(path.relative_to(root))] = sorted(ids - {0})
    return links


def tier_sets(dbc):
    groups = {}
    for name, _, season, _, key, count, cls, spec, _, spell, items in table(
        dbc, "item_set_bonus"
    ):
        if season not in ("MID1", "MID2"):
            continue
        row = groups.setdefault(
            (spec, season),
            dict(
                spec=spec,
                season=season,
                id=key,
                name=name,
                items=[i for i in items if i],
            ),
        )
        if (
            (row["id"], row["items"]) != (key, [i for i in items if i])
            or count not in (2, 4)
            or str(count) in row
        ):
            raise ValueError((spec, season, count))
        row[str(count)] = spell
    if len(groups) != 80 or any(
        not r.get("2") or not r.get("4") or len(set(r["items"])) != 5
        for r in groups.values()
    ):
        raise ValueError("Unexpected tier sets")
    return [groups[k] for k in sorted(groups)]


def fetch(sim, dbc):
    _, talents, books = inventory(dbc)
    pending = {i for t in talents for i in t[7:10]} | {i for b in books for i in b[3:5]}
    # Raid-wide vulnerability supplied by player_t, outside the Hunter spellbook.
    pending.add(259556)
    pending.update(i for ids in module_links(dbc).values() for i in ids)
    pending.update(row[k] for row in tier_sets(dbc) for k in ("2", "4"))
    seen = {0}
    raw = {}
    with ThreadPoolExecutor(4) as pool:
        while pending - seen:
            ids = sorted(pending - seen)
            seen.update(ids)
            pending = set()
            for batch in pool.map(
                lambda x: query(sim, x),
                [ids[i : i + 70] for i in range(0, len(ids), 70)],
            ):
                raw.update(batch)
                for block in batch.values():
                    pending.update(map(int, re.findall(r"Trigger Spell: (\d+)", block)))
            print(len(raw), "spells", len(seen) - len(raw) - 1, "missing", flush=True)
    return raw


def item_spell(sim, key, level):
    text = subprocess.check_output(
        [sim, f"spell_query=spell.id={key}@{level}"], text=True
    )
    if REVISION not in text or BUILD not in text or f"(id={key})" not in text:
        raise ValueError("Unexpected SimC build or spell")
    return text


def arcanoweave(sim):
    # unique_gear_midnight.cpp uses effect 1 times effect 2 for the wearer.
    driver, proc, buff = (
        item_spell(sim, key, 285) for key in (1283697, 1229511, 1229746)
    )
    value = re.search(r"Scaled Value: ([\d.]+) .*Trigger Spell: 1229511", driver)
    fraction = re.search(r"#2 .*?Base Value: (\d+)", driver, re.S)
    rate = re.search(r"Real PPM\s+: ([\d.]+)$", proc, re.M)
    duration = re.search(r"Duration\s+: (\d+) seconds", buff)
    if not (
        value
        and fraction
        and rate
        and duration
        and "Stat: StrAgiInt" in buff
        and "Periodic" in proc
    ):
        raise ValueError("Arcanoweave effect changed")
    return dict(
        revision=REVISION,
        item=237834,
        ilevel=285,
        driver=1283697,
        proc=1229511,
        buff=1229746,
        rate=float(rate[1]),
        duration_ms=1000 * int(duration[1]),
        primary=int(float(value[1]) * int(fraction[1]) / 100),
    )


def voidclaw(sim):
    driver = item_spell(sim, 253793, 289)
    hit = item_spell(sim, 253797, 289)
    if (
        not all(
            s in driver
            for s in (
                "Trigger Spell: 253797",
                "White Melee, White Ranged",
                "Scales with Casting Item's Level",
            )
        )
        or "School Damage (2): shadow" not in hit
    ):
        raise ValueError("Voidclaw proc changed")
    ppm = re.search(r"Real PPM\s+: ([\d.]+) \(Haste multiplier\)", driver)
    amount = re.search(r"Scaled Value: ([\d.]+) \(coefficient=", hit)
    if not ppm or not amount:
        raise ValueError("Unrecognized Voidclaw coefficients")
    return dict(
        revision=REVISION,
        item=151332,
        ilevel=289,
        driver=253793,
        spell=253797,
        rate=float(ppm[1]),
        damage=round(float(amount[1])),
    )


def critical_damage(sim, dbc):
    """Only unconditional damage multipliers covering every school."""

    def percent(key):
        text = item_spell(sim, key, LEVEL)
        matches = re.findall(
            r"Modify Crit Damage Done% \(163\)\s+Base Value: (\d+) \| Scaled Value: \1 \| Misc Value: 0x7f\b",
            text,
        )
        if len(matches) != 1:
            raise ValueError(f"Unexpected critical damage aura {key}")
        return int(matches[0])

    rows = {}
    for line in (dbc / "spell_item_enchantment.inc").read_text().splitlines():
        if '"Enchant Ring - Eyes of the Eagle ' not in line:
            continue
        found = re.match(
            r"\s*\{\s*(\d+),.*?\{\s*3,\s*0,\s*0\s*\},\s*\{[^}]+\},\s*\{\s*(\d+),", line
        )
        if not found or found[1] in rows:
            raise ValueError("Unexpected ring enchant layout")
        key = int(found[2])
        rows[found[1]] = dict(spell=key, percent=percent(key))
    if set(rows) != {"7966", "7967"}:
        raise ValueError("Missing or new enchant rank")
    return dict(
        revision=REVISION, dwarf=dict(spell=59224, percent=percent(59224)), rings=rows
    )


def weapon_ratings(sim, dbc):
    # spelleffect_data_t::average(player) applies the level-90 trinket
    # multiplier to secondary rating (-7) after spell_query's scaled value.
    text = (dbc / "sc_scale_data.inc").read_text()
    block = (
        text.split("__combat_ratings_mult_by_ilvl", 1)[1]
        .split("// Trinket Multiplier", 1)[1]
        .split("}", 1)[0]
        .split("{", 1)[1]
    )
    mult = float(re.sub(r"//[^\n]*", "", block).replace(",", " ").split()[LEVEL - 1])
    effects = []
    for line in (dbc / "spell_item_enchantment.inc").read_text().splitlines():
        if not any(
            f'"Enchant Weapon - {label} ' in line
            for label in ("Arcane Mastery", "Berserker's Rage")
        ):
            continue
        row = re.match(
            r"\s*\{\s*(\d+),.*?\{\s*3,\s*0,\s*0\s*\},\s*\{[^}]+\},\s*\{\s*(\d+),", line
        )
        if not row:
            raise ValueError("Unexpected enchant layout")
        key, driver = map(int, row.groups())
        raw = item_spell(sim, driver, LEVEL)
        if (
            "Secondary Rating (-7)" not in raw
            or "Scales with Casting Item's Level" in raw
        ):
            raise ValueError(driver)
        value, proc = re.search(
            r"Scaled Value: ([\d.]+) .*Trigger Spell: (\d+)", raw
        ).groups()
        trigger = item_spell(sim, int(proc), LEVEL)
        if "Yellow Melee" not in trigger or "Periodic" in trigger:
            raise ValueError(proc)
        rate = float(re.search(r"Real PPM\s+: ([\d.]+)$", trigger, re.M)[1])
        spell = int(re.search(r"Trigger Spell: (\d+)", trigger)[1])
        buff = item_spell(sim, spell, LEVEL)
        duration = int(re.search(r"Duration\s+: (\d+) seconds", buff)[1]) * 1000
        stat = re.search(r"Rating: (Haste|Mastery) ", buff)[1]
        effects.append(
            dict(
                id=key,
                driver=driver,
                proc=int(proc),
                buff=spell,
                stat=stat,
                rate=rate,
                duration=duration,
                rating=float(value) * mult,
            )
        )
    if {r["id"] for r in effects} != {7982, 7983, 8040, 8041} or len(effects) != 4:
        raise ValueError(effects)
    return dict(
        revision=REVISION,
        level=LEVEL,
        multiplier=mult,
        effects=effects,
        hunt=hunt_rating(sim, dbc),
        rite=rite_rules(sim, dbc, mult),
        ritual=ritual_stone(sim, mult),
    )


def hunt_rating(sim, dbc):
    raw = item_spell(sim, 1245054, LEVEL)
    cap = int(re.search(r"Max Scaling Level: (\d+)", raw)[1])
    if (
        cap != LEVEL
        or "Secondary Rating (-7)" not in raw
        or "Scales with Casting Item's Level" not in raw
    ):
        raise ValueError("Check Hunt item scaling")
    coefficient, trigger = re.search(
        r"coefficient=([\d.]+)\) \| Trigger Spell: (\d+)", raw
    ).groups()
    budget = float(
        re.search(
            r"^  \{\s*" + str(cap) + r", [^{]+\{\s*([\d.]+)f",
            (dbc / "rand_prop_points.inc").read_text(),
            re.M,
        )[1]
    )
    block = (
        (dbc / "sc_scale_data.inc")
        .read_text()
        .split("__combat_ratings_mult_by_ilvl", 1)[1]
        .split("// Weapon Multiplier", 1)[1]
        .split("}", 1)[0]
        .split("{", 1)[1]
    )
    multiplier = float(
        re.sub(r"//[^\n]*", "", block).replace(",", " ").split()[cap - 1]
    )
    driver = item_spell(sim, int(trigger), LEVEL)
    if "Periodic" not in driver or "Yellow Melee" not in driver:
        raise ValueError(trigger)
    rate = float(re.search(r"Real PPM\s+: ([\d.]+)$", driver, re.M)[1])
    durations = set()
    for buff, stat in [(1252487, "Crit"), (1252488, "Mastery")]:
        spell = item_spell(sim, buff, LEVEL)
        if "Rating: " + stat + " " not in spell:
            raise ValueError(buff)
        durations.add(int(re.search(r"Duration\s+: (\d+) seconds", spell)[1]) * 1000)
    (duration,) = durations
    cpp = (dbc.parents[1] / "player/unique_gear_midnight.cpp").read_text()
    races = re.findall(r"RACE_(\w+)", re.search(r"raid_races_12_1 = \{([^}]+)", cpp)[1])
    if set(races) != {"HUMANOID", "MECHANICAL", "BEAST"}:
        raise ValueError(races)
    return dict(
        trigger=int(trigger),
        rate=rate,
        duration=duration,
        rating=round(float(coefficient) * budget * multiplier),
        mastery_share=races.count("HUMANOID") / len(races),
    )


def mid1_trinkets(sim):
    level = 289

    def spell(key):
        return item_spell(sim, key, level)

    def duration(raw):
        return int(re.search(r"Duration\s+: (\d+) seconds", raw)[1]) * 1000

    def item(key, driver, buff):
        raw = spell(driver)
        value = float(
            re.search(r"Scaled Value: ([\d.]+) .*Trigger Spell: " + str(buff), raw)[1]
        )
        rate = float(re.search(r"Real PPM\s+: ([\d.]+)$", raw, re.M)[1])
        if "White Melee, Yellow Melee" not in raw or ("Periodic" in raw) != (
            key == 249343
        ):
            raise ValueError(driver)
        return dict(
            id=key,
            level=level,
            driver=driver,
            value=value,
            rate=rate,
            duration=duration(spell(buff)),
        )

    gaze = item(249343, 1256896, 1266686)
    window = spell(1266686)
    essence = spell(1266687)
    if (
        "Periodic Refresh Extends Duration" not in window
        or "Rating: Crit " not in spell(1262753)
    ):
        raise ValueError("Check trinket rules")
    gaze.update(
        icd=round(
            1000 * float(re.search(r"Internal Cooldown: ([\d.]+) seconds", window)[1])
        ),
        cap=int(re.search(r"Stacks\s+: (\d+) maximum", essence)[1]),
        strength_duration=duration(essence),
    )
    heart = item(249342, 1251822, 1262753)
    return dict(revision=REVISION, gaze=gaze, heart=heart)


def rite_rules(sim, dbc, mult):
    base = dbc.parents[1] / "player"
    uptime = float(
        re.search(
            r"double rite_of_the_hashey_uptime = ([\d.]+);",
            (base / "player.hpp").read_text(),
        )[1]
    )
    order = re.findall(
        r"STAT_(\w+)_RATING",
        re.search(
            r"secondary_ratings = \{([^}]+)", (base / "unique_gear.hpp").read_text()
        )[1],
    )
    if order != ["VERSATILITY", "MASTERY", "HASTE", "CRIT"] or not 0 <= uptime <= 1:
        raise ValueError(order)
    ranks = []
    for row in (dbc / "spell_item_enchantment.inc").read_text().splitlines():
        if "\"Rite of the Hash'ey " not in row:
            continue
        key, driver = map(
            int,
            re.match(
                r"\s*\{\s*(\d+),.*?\{\s*3,\s*0,\s*0\s*\},\s*\{[^}]+\},\s*\{\s*(\d+),",
                row,
            ).groups(),
        )
        raw = item_spell(sim, driver, LEVEL)
        if (
            "Secondary Rating (-7)" not in raw
            or "Scales with Casting Item's Level" in raw
        ):
            raise ValueError(driver)
        value = float(
            re.search(r"Scaled Value: ([\d.]+) .*Trigger Spell: 1297654", raw)[1]
        )
        ranks.append(dict(id=key, driver=driver, value=value * mult))
    if [r["id"] for r in ranks] != [8688, 8689]:
        raise ValueError(ranks)
    trigger = item_spell(sim, 1297654, LEVEL)
    if "Yellow Melee" not in trigger or "Periodic" in trigger:
        raise ValueError(trigger)
    rate = float(re.search(r"Real PPM\s+: ([\d.]+)$", trigger, re.M)[1])
    durations = set()
    for buff, stat in zip(
        (1297663, 1297655, 1297664, 1297665),
        ("Crit", "Haste", "Mastery", "Vers"),
        strict=True,
    ):
        raw = item_spell(sim, buff, LEVEL)
        if "Rating: " + stat + " " not in raw:
            raise ValueError(buff)
        durations.add(int(re.search(r"Duration\s+: (\d+) seconds", raw)[1]) * 1000)
    (duration,) = durations
    return dict(
        trigger=1297654, rate=rate, duration=duration, favor=uptime, ranks=ranks
    )


def zuljan(sim):
    # The legacy fixture uses both hosts at 344. Actual players can equip
    # a different level on each host. Only amounts scale, not proc rules.
    base = _zuljan_level(sim, 344)
    amounts = ("tick", "burst", "hit")
    rows = []
    for level in (318, 334, 344):
        found = _zuljan_level(sim, level) if level != 344 else base
        if any(found[k] != v for k, v in base.items() if k not in (*amounts, "level")):
            raise ValueError("unexpected level-dependent Zuljan mechanic")
        rows.append([level, *(found[k] for k in amounts)])
    return dict(base, levels=rows)


def _zuljan_level(sim, level):
    weapon, accessory, bonus, venom, burst, plain, perfected = [
        item_spell(sim, k, level)
        for k in (1291718, 1291728, 1291726, 1306635, 1306639, 1306604, 1306624)
    ]

    def rate(raw):
        if "White Melee, Yellow Melee" not in raw or "Periodic," in raw:
            raise ValueError("Check weapon trigger")
        return float(re.search(r"Real PPM\s+: ([\d.]+) \(Haste multiplier\)", raw)[1])

    def values(raw):
        return list(
            map(float, re.findall(r"Scaled Value: ([\d.]+) \(coefficient=", raw))
        )

    tick, explosion = values(weapon)
    (hit,) = values(accessory)

    def percent(raw):
        _, v = re.findall(r"Base Value: ([\d.]+)", raw)
        return float(v) / 100

    if (
        "Asynchronous Aura" not in venom
        or "nature" not in burst.lower()
        or "at Enemy in Area (16)" not in burst
        or "Chain Targets:" in plain
        or "Chain Targets: 2 |" not in perfected
        or any("School Damage (2): physical" not in r for r in (plain, perfected))
    ):
        raise ValueError("Unexpected damage rules")
    (travel,) = {
        int(re.search(r"Travel Time\s+: (\d+) seconds", r)[1]) * 1000
        for r in (plain, perfected)
    }
    return dict(
        revision=REVISION,
        level=level,
        venom_rate=rate(weapon),
        guillotine_rate=rate(accessory),
        chain=int(re.search(r"Chain Targets: (\d+)", perfected)[1]),
        chain_factor=float(re.search(r"Chain Multiplier: ([\d.]+)", perfected)[1]),
        burst_radius=int(re.search(r"Radius: 0 - (\d+) yards", burst)[1]),
        tick=tick,
        burst=explosion,
        hit=hit,
        missing=percent(accessory),
        bonus=percent(bonus),
        travel=travel,
        period=int(re.search(r"nature every (\d+) seconds", venom)[1]) * 1000,
        duration=int(re.search(r"Duration\s+: (\d+) seconds", venom)[1]) * 1000,
        cap=int(re.search(r"Stacks\s+: (\d+) maximum", venom)[1]),
    )


def ritual_stone(sim, mult):
    raw = item_spell(sim, 1297382, LEVEL)
    if (
        "Max Scaling Level: 90" not in raw
        or "Trigger Spell: 1295897" not in raw
        or "Secondary Rating (-7)" not in raw
    ):
        raise ValueError("Check Ritual Stone")
    amount = float(re.search(r"Scaled Value: ([\d.]+) \(coefficient=", raw)[1]) * mult
    driver = item_spell(sim, 1295897, LEVEL)
    if "Periodic" not in driver or "White Melee" not in driver:
        raise ValueError(1295897)
    rate = float(re.search(r"Real PPM\s+: ([\d.]+)$", driver, re.M)[1])
    durations = set()
    for key, stat in zip(
        range(1295898, 1295902), ("Vers", "Crit", "Haste", "Mastery"), strict=True
    ):
        buff = item_spell(sim, key, LEVEL)
        if "Rating: " + stat + " " not in buff:
            raise ValueError(key)
        durations.add(int(re.search(r"Duration\s+: (\d+) seconds", buff)[1]) * 1000)
    (duration,) = durations
    return dict(trigger=1295897, rate=rate, duration=duration, rating=round(amount))


def ulatek(sim):
    level = 344
    equip, use, hit, stack = [
        item_spell(sim, k, level) for k in (1297760, 1297761, 1305374, 1305376)
    ]
    primary, damage, gain = map(
        float, re.findall(r"Scaled Value: ([\d.]+) \(coefficient=", equip)
    )
    if (
        "White Melee, Yellow Melee" not in use
        or "School Damage (2): physical" not in hit
    ):
        raise ValueError("Check Ulatek")
    return dict(
        revision=REVISION,
        level=level,
        primary=primary,
        damage=damage,
        gain=gain,
        cap=int(re.search(r"Stacks\s+: (\d+) maximum", stack)[1]),
        duration=int(re.search(r"Duration\s+: (\d+) seconds", use)[1]) * 1000,
        cooldown=int(re.search(r"^Cooldown\s+: (\d+) seconds", use, re.M)[1]) * 1000,
        rate=float(re.search(r"Real PPM\s+: ([\d.]+) \(Haste multiplier\)", use)[1]),
        velocity=float(re.search(r"Velocity\s+: ([\d.]+) yards/sec", hit)[1]),
    )


def mid2_effects(sim, dbc):
    def spell(key, level=344):
        return item_spell(sim, key, level)

    def duration(raw):
        return 1000 * int(re.search(r"Duration\s+: (\d+) seconds", raw)[1])

    def rate(raw):
        return float(re.search(r"Real PPM\s+: ([\d.]+)$", raw, re.M)[1])

    def scaled(raw):
        return list(
            map(float, re.findall(r"Scaled Value: (-?[\d.]+) \(coefficient=", raw))
        )

    def base(raw):
        return list(map(float, re.findall(r"Base Value: (-?[\d.]+)", raw)))

    def mult(name):
        block = (
            (dbc / "sc_scale_data.inc")
            .read_text()
            .split("__combat_ratings_mult_by_ilvl", 1)[1]
            .split("// " + name + " Multiplier", 1)[1]
            .split("}", 1)[0]
            .split("{", 1)[1]
        )
        return float(re.sub(r"//[^\n]*", "", block).replace(",", " ").split()[343])

    mail = spell(86538, 90)
    if (
        "Requires armor   : Mail Head" not in mail
        or "Stat: Agi |" not in mail
        or "Modify Total Stat% (137)" not in mail
    ):
        raise ValueError("Check Hunter Mail Specialization")
    legs, neck = spell(1307906), spell(1317582)
    jewelry = mult("Jewelry") / mult("Trinket")
    l, n = spell(1307910), spell(1317581)
    if (
        any("Periodic Refresh Extends Duration" not in x for x in (l, n))
        or duration(l) != duration(n)
        or rate(legs) != rate(neck)
    ):
        raise ValueError("Check Venomcursed rules")
    crit_value, penalty = scaled(legs)
    leg_up, leg_down = int(crit_value), int(penalty)
    double_up, double_down = [int(2 * x) for x in scaled(legs)]
    neck_up, neck_down = [int(x * jewelry) for x in scaled(neck)]
    coeff = scaled(spell(1288183, 289))
    fire, dot, mastery = map(spell, (1286970, 1287663, 1287771))
    period = 1000 * int(re.search(r"cosmic every (\d+) seconds", dot)[1])
    if "Can't Crit (93)" not in fire or "Periodic Can Crit" in dot:
        raise ValueError("Check rune critical damage")
    if "Asynchronous Aura" not in mastery or "Trigger Spell: 1288183" not in spell(
        1279599
    ):
        raise ValueError("Omnium changed")
    return dict(
        revision=REVISION,
        hunter_mail=1.0 + base(mail)[0] / 100,
        crit_value=crit_value,
        penalty=penalty,
        jewelry=jewelry,
        leg_up=leg_up,
        leg_down=leg_down,
        double_up=double_up,
        double_down=double_down,
        neck_up=neck_up,
        neck_down=neck_down,
        rate=rate(legs),
        duration=duration(l),
        diamond=base(spell(1258209, 90))[0] / 100,
        lining=int(scaled(spell(1283697, 331))[0] * base(spell(1283697, 331))[1] / 100),
        rune_rate=rate(spell(1279599)),
        rune_duration=duration(mastery),
        cap=int(re.search(r"Stacks\s+: (\d+) maximum", mastery)[1]),
        mastery=int(coeff[2]) * base(mastery)[1] / 100,
        fire=int(coeff[0]) * base(fire)[1] / 100 * (1 + base(spell(1279614))[0] / 100),
        tick=int(coeff[0]) * base(dot)[1] / 100 * period / duration(dot),
        dot=duration(dot),
        period=period,
    )
