"""Reconcile market set thresholds with client effects and the pinned SimC spell list."""

import argparse
from collections import defaultdict
import csv
import json
from pathlib import Path
import re
import subprocess
from .market_equipment import FIXTURES, ROOT, BUILDS
from .market_sets import catalog


def thresholds():
    gear = json.loads((FIXTURES / "role-equipment-m57.json").read_bytes())
    with (ROOT / "docs/gildra-engine/market-sets-m56.csv").open() as f:
        ids = [int(r["set_id"]) for r in csv.DictReader(f)]
    rows = [(key, *r) for key in ids for r in gear["spells"][str(key)]]
    if (
        len(set(ids)) != 61
        or len(rows) != 112
        or len(set(rows)) != 112
        or len({r[2] for r in rows}) != 91
    ):
        raise ValueError("unexpected market thresholds")
    return rows


def native(source):
    sets = catalog(source)
    if any(key in sets for key, *_ in thresholds()):
        raise ValueError("recheck native set support")
    text = (source / "engine/dbc/generated/sc_spell_data.inc").read_text()
    if BUILDS[0] not in text.splitlines()[0]:
        raise ValueError("unexpected spell build")
    names = {
        int(m[2]): m[1] for m in re.finditer(r'^  \{ "(.*)"\s*,\s*(\d+),', text, re.M)
    }
    if len(names) != 31636:
        raise ValueError(f"incomplete SimC spell table {len(names)}")
    return names


def fetch(output, *, linked=()):
    if any(type(x) is not int or x <= 0 for x in linked):
        raise ValueError("invalid linked ID")
    ids = ",".join(str(i) for i in sorted({x[2] for x in thresholds()} | set(linked)))
    extra = ",'SpellClassOptions'" if linked else ""
    sql = f"""BEGIN READ ONLY; SET LOCAL statement_timeout='600s';
SELECT json_build_array(b.version,r.table_name,r.source_artifact_id,r.payload)
FROM game_builds b CROSS JOIN unnest(ARRAY[{ids}]::bigint[]) AS wanted(id)
CROSS JOIN LATERAL (
 SELECT table_name,source_artifact_id,payload FROM catalog_db2_rows
 WHERE build_id=b.id AND table_name IN ('SpellName','Spell') AND locale='en_US' AND row_id=wanted.id
 UNION ALL
 SELECT table_name,source_artifact_id,payload FROM catalog_db2_rows
 WHERE build_id=b.id AND table_name IN ('SpellEffect','SpellMisc','SpellLevels','SpellAuraOptions','SpellScaling'{extra})
 AND locale='en_US' AND payload ? 'SpellID' AND NULLIF(payload->>'SpellID','')::bigint=wanted.id
 OFFSET 0
) r WHERE b.product_id=1 AND b.version IN ('{BUILDS[0]}','{BUILDS[1]}');
COMMIT;"""
    tmp = output.with_suffix(".tmp")
    with tmp.open("w") as f:
        subprocess.run(
            "docker exec -i gildra-postgres-1 psql -XqAt -v ON_ERROR_STOP=1 -U gildra -d gildra".split(),
            input=sql,
            text=True,
            stdout=f,
            check=True,
        )
    tmp.replace(output)


def load(path, *, linked=()):
    tables = {b: {} for b in BUILDS}
    sources = {}
    with path.open() as f:
        for build, table, source, row in map(json.loads, f):
            key = table, int(row["ID"])
            if (
                not source
                or sources.setdefault((build, table), source) != source
                or key in tables[build]
            ):
                raise ValueError("ambiguous client source")
            tables[build][key] = row
    data = tables[BUILDS[0]]
    if data != tables[BUILDS[1]] or len(data) != (497 if linked else 442):
        raise ValueError("incomplete or conflicting client records")
    spells = defaultdict(lambda: defaultdict(list))
    for (table, i), r in sorted(data.items()):
        spell = i if table in ("SpellName", "Spell") else int(r["SpellID"])
        spells[spell][table].append(r)
    if spells.keys() != {r[2] for r in thresholds()} | set(linked):
        raise ValueError("unknown spell")
    return spells


def scaling(source):
    text = (source / "engine/dbc/generated/sc_scale_data.inc").read_text()
    if BUILDS[0] not in text.splitlines()[0]:
        raise ValueError("different scaling build")
    item = (
        text.split("__spell_scaling[][90] = {", 1)[1]
        .split("// Item\n", 1)[1]
        .split("}", 1)[0]
    )
    values = [float(x) for x in re.findall(r"[\d.]+(?=,)", re.sub("//.*", "", item))]
    if len(values) != 90:
        raise ValueError("unexpected scaling table")
    return values


# Rating masks from data_enums.hh. Preserve partial rating masks for the action layer.
STATS = {
    22: {
        1: "Armor",
        4: "FireResistance",
        32: "ShadowResistance",
        64: "ArcaneResistance",
    },
    29: {0: "Strength", 1: "Agility", 2: "Stamina", 3: "Intellect"},
    189: {
        256: "MeleeCrit",
        768: "MeleeRangedCrit",
        131072: "MeleeHaste",
        96: "MeleeRangedHit",
        1792: "Crit",
        917504: "Haste",
        1879048192: "Versatility",
        33554432: "Mastery",
        4: "Dodge",
        8: "Parry",
    },
}


def classify(spell, record):
    (misc,) = record["SpellMisc"]
    effects = record["SpellEffect"]
    if not effects or any(int(r["DifficultyID"]) for r in effects + [misc]):
        raise ValueError("missing or ambiguous difficulty")
    if spell in (128410, 128411, 365043):
        description = record["Spell"][0]["Description_lang"]
        if not (
            "PvP" in description or "Arenas, Battlegrounds, and War Mode" in description
        ):
            raise ValueError("recheck PvP conditions")
        return "PvpOnly"
    if record.get("SpellAuraOptions") or any(
        int(e["EffectTriggerSpell"]) for e in effects
    ):
        return "Proc"
    if any(int(e["EffectAura"]) in (107, 108) for e in effects):
        return "SpellModifier"
    if len(effects) != 1:
        return "Composite"
    e = effects[0]
    aura = int(e["EffectAura"])
    if aura not in STATS:
        return "Other"
    if int(e["EffectMiscValue_0"]) not in STATS[aura]:
        return "PartialRating"
    if (
        (int(misc["Attributes_0"]) & 64) == 0
        or e["Effect"] != "6"
        or e["ImplicitTarget_0"] != "1"
        or e["ScalingClass"] != "-1"
        or not float(e["Coefficient"])
        or any(
            float(e[k])
            for k in (
                "EffectRealPointsPerLevel",
                "Variance",
                "EffectAuraPeriod",
                "EffectMiscValue_1",
                "ImplicitTarget_1",
            )
        )
    ):
        return "Other"
    return STATS[aura][int(e["EffectMiscValue_0"])]


def compile_data(source, records, report, rust):
    names = native(source)
    values = scaling(source)
    spells = load(records)
    if {s for s in spells if s in names} != {55564, 131556}:
        raise ValueError("unexpected SimC coverage")
    entries = {}
    with report.open("w") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(
            "set_id pieces spell spec tree native_spell category effects aura misc trigger proc_pct min_level max_level coefficient scaled_90".split()
        )
        for key, count, spell, spec, tree in sorted(thresholds()):
            record = spells[spell]
            kind = classify(spell, record)
            effects = sorted(record["SpellEffect"], key=lambda x: int(x["EffectIndex"]))

            def field(k):
                return "/".join(e[k] for e in effects)

            amount = ""
            c = ""
            lo = hi = ""
            if kind in {s for mapping in STATS.values() for s in mapping.values()}:
                (scale,) = record["SpellScaling"]
                lo = max(1, int(scale["MinScalingLevel"]))
                hi = int(scale["MaxScalingLevel"]) or 90
                if not 1 <= lo <= hi <= 90:
                    raise ValueError("invalid level bounds")
                c = round(float(effects[0]["Coefficient"]), 6)
                amount = round(values[hi - 1] * c, 6)
                code = f"Formula::Scaled(Stat::{kind}, {c}, {lo}, {hi})"
            elif kind == "PvpOnly":
                code = "Formula::PvpOnly"
            else:
                code = "Formula::Unresolved"
            entries[spell] = code
            writer.writerow(
                [
                    key,
                    count,
                    spell,
                    spec,
                    tree,
                    int(spell in names),
                    kind,
                    field("Effect"),
                    field("EffectAura"),
                    field("EffectMiscValue_0"),
                    field("EffectTriggerSpell"),
                    "/".join(
                        r["ProcChance"] for r in record.get("SpellAuraOptions", [])
                    ),
                    lo,
                    hi,
                    c,
                    amount,
                ]
            )
    with rust.open("w") as f:
        print(
            "// Generated by retail_search.market_set_spells for 12.1.0.69587.", file=f
        )
        print("const SCALE: [f64; 90] = [", file=f)
        for v in values:
            print(f"    {v},", file=f)
        print("];", file=f)
        print("const SPELLS: &[(u32, Formula)] = &[", file=f)
        for spell, code in sorted(entries.items()):
            print(f"    ({spell}, {code}),", file=f)
        print("];", file=f)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arg in ("source", "records", "report", "rust"):
        p.add_argument(arg, type=Path)
    p.add_argument("--fetch", action="store_true")
    args = p.parse_args()
    if args.fetch:
        fetch(args.records)
    compile_data(args.source, args.records, args.report, args.rust)
