"""Generate scoped modifiers for legacy sets using the two archived client builds."""

import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path
import subprocess
from .market_set_actions import matches
from .market_set_spells import BUILDS, fetch, thresholds

LINKED = (
    129960,
    131634,
    18562,
    204336,
    113656,
    117418,
    121253,
    47585,
    35395,
    102342,
    51490,
    2061,
    344179,
    187880,
    131649,
    61258,
    87204,
    34914,
    147732,
    192106,
    318038,
)
# Restrict spell masks to reviewed action IDs. Keep range and radius separate.
MASKS = {
    (44299, 107, 11): ("CooldownMs", [204336]),
    (38417, 107, 11): ("CooldownMs", [18562]),
    (131739, 107, 11): ("CooldownMs", [102342]),
    (131549, 108, 11): ("CooldownPercent", [51490]),
    (131562, 107, 5): ("RangeYards", [113656, 117418, 121253]),
    (131562, 107, 6): ("RadiusYards", [113656, 117418]),
    (26171, 108, 0): ("HealingPercent", [2061]),
    (33018, 108, 18): ("ProcPercent", [187880]),
}


def read(path):
    tables = {b: {} for b in BUILDS}
    with path.open() as f:
        for version, table, source, row in map(json.loads, f):
            key = table, int(row["ID"])
            if not source or key in tables[version]:
                raise ValueError("ambiguous record")
            tables[version][key] = row
    a, b = tables.values()
    # Swiftmend healing differs in PvP. Only its class mask is used here.
    k = "SpellEffect", 10065
    if (
        a[k]["SpellID"] != "18562"
        or b[k]["SpellID"] != "18562"
        or (a[k].pop("PvpMultiplier"), b[k].pop("PvpMultiplier")) != ("1.25", "1")
    ):
        raise ValueError("review Swiftmend")
    if len(a) != 636 or a != b:
        raise ValueError("client drift")
    spells = defaultdict(lambda: defaultdict(list))
    for (t, i), r in sorted(a.items()):
        spells[i if t in ("SpellName", "Spell") else int(r["SpellID"])][t].append(r)
    if spells.keys() != {r[2] for r in thresholds()} | set(LINKED):
        raise ValueError("missing linked spell")
    return spells


def durations():
    sql = """BEGIN READ ONLY;
SELECT json_build_array(b.version,r.payload) FROM catalog_db2_rows r JOIN game_builds b ON b.id=r.build_id
WHERE b.product_id=1 AND b.version IN ('12.1.0.69587','12.1.5.70783') AND r.locale='en_US' AND r.table_name='SpellDuration' AND r.row_id IN (27,28,32);COMMIT;"""
    text = subprocess.run(
        "docker exec -i gildra-postgres-1 psql -XqAt -v ON_ERROR_STOP=1 -U gildra -d gildra".split(),
        input=sql,
        text=True,
        capture_output=True,
        check=True,
    ).stdout
    values = {b: {} for b in BUILDS}
    for b, r in map(json.loads, text.splitlines()):
        if r["Duration"] != r["MaxDuration"] or int(r["DurationPerResource"]):
            raise ValueError("variable duration")
        values[b][int(r["ID"])] = int(r["Duration"])
    a, b = values.values()
    if a != b or len(a) != 3:
        raise ValueError("duration drift")
    return a


def compile_events(path, output, report):
    data = read(path)
    times = durations()

    def one(i, t="SpellEffect"):
        (r,) = data[i][t]
        return r

    def cls(i):
        return one(i, "SpellClassOptions")

    def duration(i):
        return times[int(one(i, "SpellMisc")["DurationIndex"])]

    def effect(i, aura, misc=0):
        (e,) = [
            x
            for x in data[i]["SpellEffect"]
            if int(x["EffectAura"]) == aura and int(x["EffectMiscValue_0"]) == misc
        ]
        if e["Effect"] != "6" or int(e["DifficultyID"]) or float(e["Variance"]):
            raise ValueError("unsupported event")
        return e

    def amount(i, aura, misc=0):
        e = effect(i, aura, misc)
        if float(e["Coefficient"]) or int(e["ScalingClass"]):
            raise ValueError("expected fixed amount")
        return int(e["EffectBasePointsF"])

    def text(i):
        return one(i, "Spell")["Description_lang"]

    def require(ok):
        if not ok:
            raise ValueError("event semantics changed")

    entries = defaultdict(list)
    evidence = []

    def add(spell, kind, args, targets=()):
        entries[spell].append(f"Term::{kind}(" + ", ".join(map(str, args)) + ")")
        evidence.append(
            (spell, kind, "/".join(map(str, targets)), "/".join(map(str, args)))
        )

    for (spell, aura, misc), (kind, targets) in MASKS.items():
        e = effect(spell, aura, misc)
        observed = [
            i
            for i in LINKED
            if data[i].get("SpellClassOptions") and matches(e, cls(spell), cls(i))
        ]
        if sorted(observed) != sorted(targets):
            raise ValueError((spell, observed))
        for target in targets:
            add(spell, kind, [target, amount(spell, aura, misc)], [target])
    add(29171, "CritPoints", [amount(29171, 290)])
    add(61256, "FocusRegenPercent", [amount(61256, 110, 2)])
    require("outdoors" in text(23218) and "Feline Swiftness" in text(23218))
    add(23218, "OutdoorFormSpeed", [amount(23218, 129)])
    for spell, trigger, flag, misc in [
        (92711, 129960, 1024, 10),
        (131633, 131634, 16, 11),
        (31829, 131649, 139944, 0),
    ]:
        opt = one(spell, "SpellAuraOptions")
        require(
            int(opt["ProcChance"]) == 100
            and int(opt["ProcTypeMask_0"]) == flag
            and int(effect(spell, 42, misc)["EffectTriggerSpell"]) == trigger
        )
    require(
        "Dispersion" in text(92711)
        and one(47585, "SpellName")["Name_lang"] == "Dispersion"
    )
    add(
        92711,
        "DispersionSpeed",
        [amount(129960, 31, 10), duration(129960)],
        [47585, 129960],
    )
    strength = effect(131634, 29)
    scale = one(131634, "SpellScaling")
    require(
        "Crusader Strike" in text(131633)
        and one(35395, "SpellName")["Name_lang"] == "Crusader Strike"
        and int(strength["ScalingClass"]) == -1
        and scale["MinScalingLevel"] == scale["MaxScalingLevel"] == "0"
    )
    add(
        131633,
        "CrusaderStrength",
        [round(float(strength["Coefficient"]), 6), duration(131634)],
        [35395, 131634],
    )
    power = one(131649)
    icd = int(one(31829, "SpellAuraOptions")["ProcCategoryRecovery"])
    require(
        power["Effect"] == "30"
        and power["EffectMiscValue_0"] == "9"
        and icd == 1000 * amount(31829, 4)
    )
    add(31829, "DirectHitHolyPower", [int(power["EffectBasePointsF"]), icd], [131649])
    require(
        "$61258t1" in text(61257)
        and "$/10;61258s1" in text(61257)
        and one(61257, "SpellAuraOptions")["ProcChance"] == "100"
    )
    add(
        61257,
        "SnareRunicPower",
        [
            amount(61258, 24, 6) / 10,
            int(one(61258)["EffectAuraPeriod"]),
            duration(61258),
        ],
        [61258],
    )
    require("$87204d" in text(131556) and effect(87204, 7)["ImplicitTarget_0"] == "25")
    add(131556, "DispelFear", [duration(87204)], [34914, 87204])
    require("$147732s1" in text(131554) and "Flametongue Weapon" in text(131554))
    add(
        131554,
        "FlametongueSlow",
        [amount(147732, 33), duration(147732)],
        [318038, 147732],
    )
    with output.open("w") as f:
        print(
            "// Generated by retail_search.market_set_events. PvE mechanics before activation checks.",
            file=f,
        )
        print("pub fn terms(id: u32) -> &'static [Term] {\n    match id {", file=f)
        for id, code in sorted(entries.items()):
            print(f"        {id} => &[", file=f)
            for s in code:
                print(f"            {s},", file=f)
            print("        ],", file=f)
        print("        _ => &[],\n    }\n}", file=f)
    with report.open("w") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["spell", "term", "linked", "arguments"])
        w.writerows(sorted(evidence))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arg in ("path", "output", "report"):
        p.add_argument(arg, type=Path)
    p.add_argument("--fetch", action="store_true")
    args = p.parse_args()
    if args.fetch:
        fetch(args.path, linked=LINKED)
    compile_events(args.path, args.output, args.report)
