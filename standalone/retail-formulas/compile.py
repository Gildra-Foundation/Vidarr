"""Compile normalized Live data into Rust constants without starting SimC."""

import json
import re
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
import sys
from rating_data import emit_ratings
from source import BUILD, LEVEL, REVISION
from stock_compile import emit_items
from caster_data import emit_cloth
from specialization_data import emit_roster

ROOT = Path(__file__).parent / "data"


def read(name):
    return [
        json.loads(line) for line in (ROOT / (name + ".jsonl")).read_text().splitlines()
    ]


def catalog():
    manifest = json.loads((ROOT / "manifest.json").read_text())
    spells = {s["id"]: s for s in read("spells")}
    talents = read("talents")
    book = read("book")
    if (
        len(spells) != 5743
        or len(talents) != 3435
        or manifest["revision"] != "18428cd"
        or manifest["level"] != 90
    ):
        raise ValueError("Unexpected snapshot")
    for key, mask in [(113746, 1), (1490, 126), (259556, 127)]:
        effect = spells[key]["effects"][0]
        if effect["aura"] != 87 or int(effect["misc"], 16) != mask:
            raise ValueError(f"Unexpected raid vulnerability mask for {key}")
    return manifest, spells, talents, book


def passive_scale(s, e):
    # sc_warrior.cpp:7893-7898, register_passive_effect_override after rank scaling.
    return 0.1 if s["id"] == 383852 and e["index"] in (1, 2) else 1.0


def classify(s, e):
    # rapid_fire_t counts the initial shot and reads Take Aim in milliseconds.
    if (s["id"], e["index"]) == (257044, 1):
        return "Flat"
    if (s["id"], e["index"]) == (1273132, 2):
        return "Seconds"
    # sc_hunter.cpp steady_shot_t::execute and hunter_t::trigger_eagles_mark
    if (s["id"], e["index"]) == (56641, 2):
        return "Seconds"
    if (s["id"], e["index"]) == (1219616, 1):
        return "Fraction"
    kind, aura = e["type"], e["aura"]
    if s["meta"].get("mastery") and e.get("sp"):
        return "Mastery"
    if kind in (64, 32) and e.get("trigger"):
        return "Trigger"
    if kind == 30 and e.get("resource") not in (None, "none"):
        return "Resource"
    if kind == 136 or aura == 20:
        return "HealthFraction"
    if kind == 137:
        return "ResourceFraction"
    if kind == 31:
        return "WeaponFraction"
    amount = {2: "Damage", 10: "Heal"}.get(kind) or {
        3: "DamageTick",
        53: "DamageTick",  # periodic leech, damage component only
        8: "HealTick",
        69: "Absorb",
    }.get(aura)
    if amount and (e["value"] or e.get("sp") or e.get("ap")):
        return amount
    if e.get("sp") or e.get("ap"):
        return "Unresolved"
    if aura in (
        193,
        271,
        118,
        133,
        379,
        108,
        218,
        87,
        137,
        429,
        531,
        344,
        454,
        79,
        259,
    ):
        return "Multiplier"
    if "read" in e:
        return {"percent": "Fraction", "time_value": "Seconds"}[e["read"]]
    if aura == 443:
        return "Leech"
    if aura in (418, 110, 107, 219, 411, 453, 341):
        return "Flat"
    if aura == 290:
        return "CritChance"
    if aura in (42, 23) and e.get("trigger"):
        return "ProcLink"
    return "Unresolved"


def quoted(text):
    return json.dumps(text, ensure_ascii=False)


def divisor(manifest, e):
    aliases = {
        "rune": "runes",
        "soul_shard": "soul_shards",
        "astral_power": "lunar_power",
    }
    resource = e["resource"]
    return manifest["divisors"][aliases.get(resource, resource)]


def chance(meta):
    if "Proc Chance" not in meta:
        return "None"
    (text,) = meta["Proc Chance"]
    percent = int(re.fullmatch(r"(\d+)%", text)[1])
    return f"Some({percent})"


def velocity(meta):
    if "Velocity" not in meta:
        return "None"
    (text,) = meta["Velocity"]
    speed = Decimal(re.fullmatch(r"([0-9.]+) yards/sec", text)[1])
    if not speed.is_finite() or speed <= 0:
        raise ValueError(text)
    return f"Some({speed}f64)"


def timing(meta):
    def ms(seconds):
        value = Decimal(seconds) * 1000
        if not value.is_finite() or value < 0 or value != int(value):
            raise ValueError(seconds)
        return int(value)

    def field(name):
        if name not in meta:
            return "None"
        (text,) = meta[name]
        if name == "Duration" and text == "Aura (infinite)":
            return "Some(Lifetime::Infinite)"
        value = ms(re.fullmatch(r"([0-9.]+) seconds", text)[1])
        if name == "Duration":
            return f"Some(Lifetime::Finite({value}))"
        return f"Some({value})"

    charges = "None"
    if "Charges" in meta:
        (text,) = meta["Charges"]
        count, cooldown = re.fullmatch(
            r"(\d+) \(([0-9.]+) seconds cooldown\)", text
        ).groups()
        charges = f"Some(Charges{{count:{count},recharge_ms:{ms(cooldown)}}})"
    return f'Timing{{cast_ms:{field("Cast Time")},duration:{field("Duration")},gcd_ms:{field("GCD")},cooldown_ms:{field("Cooldown")},internal_ms:{field("Internal Cooldown")},category_ms:{field("Category Cooldown")},charges:{charges}}}'


def proc_rate(meta):
    if "Real PPM" not in meta:
        return "None"
    (text,) = meta["Real PPM"]
    number, options = re.fullmatch(r"([0-9.]+)(?: \((.*)\))?", text).groups()
    modifiers = (options or "").split(", ")
    haste = "Haste multiplier" in modifiers
    rest = ", ".join(v for v in modifiers if v != "Haste multiplier")
    return f"Some(ProcRate{{base:{float(number)},haste:{str(haste).lower()},modifiers:{quoted(rest)}}})"


def max_stacks(meta):
    if "Stacks" not in meta:
        return "None"
    (text,) = meta["Stacks"]
    maximum = re.fullmatch(r"(?:\d+ initial, )?(\d+) maximum", text)[1]
    return f"Some({maximum})"


def cost(meta):
    rows = meta.get("Resource", [])
    if not rows:
        return "Cost::Absent"
    if len(rows) != 1:
        return "Cost::Complex"
    span = re.fullmatch(
        r"([0-9.]+) - ([0-9.]+) ([A-Za-z ]+) \((\d+)\) \(id=\d+\)", rows[0]
    )
    if span:
        low, high, resource, kind = span.groups()
        if float(low) > float(high):
            raise ValueError(rows)
        return f"Cost::Range{{kind:{kind},resource:{quoted(resource)},minimum:{float(low)},maximum:{float(high)}}}"
    match = re.fullmatch(r"([0-9.]+)(%?) ([A-Za-z ]+) \((\d+)\) \(id=\d+\)", rows[0])
    if not match:
        return "Cost::Complex"
    amount, percent, resource, kind = match.groups()
    if percent:
        if resource != "Base Mana":
            return "Cost::Complex"
        return f"Cost::BaseManaFraction({Decimal(amount)/100:.12f})"
    return (
        f"Cost::Fixed{{kind:{kind},resource:{quoted(resource)},amount:{float(amount)}}}"
    )


def delay(e):
    ms = e.get("delay_ms", 0)
    if ms < 0 or int(ms) != ms:
        raise ValueError(ms)
    return int(ms)


def emit_fury_provisions(data, manifest, line):
    profile = dict(
        version=1,
        build=BUILD,
        level=LEVEL,
        spec=72,
        race="dwarf",
        potion_duration_ms=30000,
        potion_cooldown_ms=300000,
        potion_condition="target.time_to_die>300|buff.recklessness.up|target.time_to_die<25",
    )
    if (
        (manifest["build"], manifest["revision"], manifest["level"])
        != (BUILD, REVISION, LEVEL)
        or manifest["specs"].get("72") != [1, "WARRIOR_FURY"]
        or not data.get("sources")
        or not data["sources"][0].startswith(REVISION + ":")
    ):
        raise ValueError("Incompatible Fury provision snapshot")
    for key, expected in profile.items():
        if type(data.get(key)) is not type(expected) or data[key] != expected:
            raise ValueError(f"Unsupported Fury provision {key}")

    # Pin the M75 spell/effect IDs, coefficients and budgets independently
    # of the rounded results. Even a changed coefficient can round identically.
    inputs = data.get("inputs")
    canonical = json.dumps(inputs, sort_keys=True, separators=(",", ":")).encode()
    if sha256(canonical).hexdigest() != (
        "c18c4aef017e5dd634220fd81bb9741bb600d97a1ddfbaaf0b676b9a817e5dbf"
    ):
        raise ValueError("Changed Fury provision scaling inputs")
    scales = {
        "food_strength": inputs["player_scale"],
        "augmentation_strength": inputs["player_scale"],
        "flask_mastery_rating": inputs["item_budget"] * inputs["trinket_cr"],
        "potion_strength": inputs["item_budget"],
    }
    for name, scale in scales.items():
        coefficient = inputs[name.split("_")[0]]["coefficient"]
        value = int(coefficient * scale + inputs["epsilon"])
        if type(data.get(name)) is not int or data[name] != value:
            raise ValueError(f"Inconsistent Fury provision {name}")
    for name in scales:
        line(f"pub const FURY_{name.upper()}:f64={data[name]}.0;")
    for name in ("potion_duration_ms", "potion_cooldown_ms"):
        line(f"pub const FURY_{name.upper()}:u64={data[name]};")


def emit(out):
    manifest, spells, talents, book = catalog()

    def line(s):
        print(s, file=out)

    emit_fury_provisions(
        json.loads((ROOT / "fury_provisions.json").read_text()), manifest, line
    )
    sockets = read("sockets")
    ids = [row["id"] for row in sockets]
    if len(ids) != 75 or ids != sorted(set(ids)):
        raise ValueError("Incomplete or unsorted socket table")
    line("pub static SOCKETS: &[sockets::Gem] = &[")
    for row in sockets:
        fields = ",".join(f"{key}:{value}" for key, value in row.items())
        line("sockets::Gem{" + fields + "},")
    line("];")
    emit_items(ROOT / "stock_items.tsv", manifest, line)
    emit_cloth(ROOT, manifest, line)
    emit_roster(ROOT, manifest, book, spells, talents, line)
    emit_ratings(json.loads((ROOT / "ratings.json").read_text()), manifest, line)
    mid2 = json.loads((ROOT / "mid2_effects.json").read_text())
    if mid2.pop("revision") != manifest["revision"]:
        raise ValueError("Invalid MID2 revision")
    line(
        "pub const MID2:mid2::Rule=mid2::Rule{"
        + ",".join(f"{key}:{value}" for key, value in mid2.items())
        + "};"
    )
    u = json.loads((ROOT / "ulatek.json").read_text())
    if u.pop("revision") != manifest["revision"] or min(u.values()) <= 0:
        raise ValueError("Invalid Ulatek data")
    line(
        "pub const ULATEK:trinkets::UlatekRule=trinkets::UlatekRule{"
        + ",".join(f"{key}:{value}" for key, value in u.items())
        + "};"
    )
    z = json.loads((ROOT / "zuljan.json").read_text())
    levels = z.pop("levels")
    if (
        [r[0] for r in levels] != [318, 334, 344]
        or any(len(r) != 4 or not all(0 < x < float("inf") for x in r) for r in levels)
        or levels[-1] != [z["level"], z["tick"], z["burst"], z["hit"]]
    ):
        raise ValueError("Invalid Zuljan item scaling")
    line("pub const ZULJAN_LEVELS:&[(u32, zuljan::Damage)]=&[")
    for level, tick, burst, hit in levels:
        line(f"({level}, zuljan::Damage{{tick:{tick},burst:{burst},hit:{hit}}}),")
    line("];")
    if z.pop("revision") != manifest["revision"] or min(z.values()) <= 0:
        raise ValueError("Invalid Zuljan data")
    line(
        "pub const ZULJAN:zuljan::Rule=zuljan::Rule{"
        + ",".join(f"{key}:{value}" for key, value in z.items())
        + "};"
    )
    trinkets = json.loads((ROOT / "mid1_trinkets.json").read_text())
    if trinkets["revision"] != manifest["revision"]:
        raise ValueError("Mixed trinket data")
    for name in ("heart", "gaze"):
        item = trinkets[name]
        if (
            min(item["duration"], item["value"], item["rate"]) <= 0
            or item["duration"] % 1000
        ):
            raise ValueError(item)
        line(
            "pub const "
            + name.upper()
            + ":trinkets::Rule=trinkets::Rule{{id:{id},level:{level},driver:{driver},rate:{rate},value:{value},duration:{duration}}};".format(
                **item
            )
        )
    line(
        "pub const GAZE_ICD:u64={icd};pub const ESSENCE_DURATION:u64={strength_duration};pub const ESSENCE_CAP:usize={cap};".format(
            **trinkets["gaze"]
        )
    )
    weapons = json.loads((ROOT / "weapon_ratings.json").read_text())
    if (weapons["revision"], weapons["level"]) != (
        manifest["revision"],
        manifest["level"],
    ):
        raise ValueError("Mismatched enchant data")
    line(
        "pub const HUNT:enchants::HuntRule=enchants::HuntRule{{trigger:{trigger},rate:{rate},duration:{duration},rating:{rating}.0,mastery_share:{mastery_share}}};".format(
            **weapons["hunt"]
        )
    )
    line(
        "pub const RITUAL:enchants::RitualRule=enchants::RitualRule{{trigger:{trigger},rate:{rate},duration:{duration},rating:{rating}.0}};".format(
            **weapons["ritual"]
        )
    )
    rite = weapons["rite"]
    line(
        "pub const RITE:enchants::RiteRule=enchants::RiteRule{{trigger:{trigger},rate:{rate},duration:{duration},favor:{favor},ranks:[".format(
            **rite
        )
        + ",".join("({id},{value})".format(**r) for r in rite["ranks"])
        + "]};"
    )
    line("pub const WEAPON_RATINGS:&[enchants::RatingProc]=&[")
    for e in weapons["effects"]:
        if (
            e["stat"] not in ("Haste", "Mastery")
            or min(e["rate"], e["duration"], e["rating"]) <= 0
        ):
            raise ValueError(e)
        line(
            "enchants::RatingProc{{id:{id},trigger:{proc},buff:{buff},stat:enchants::Stat::{stat},rate:{rate},duration:{duration},rating:{rating}}},".format(
                **e
            )
        )
    line("];")
    crit = json.loads((ROOT / "critical_damage.json").read_text())
    if (
        crit["revision"] != manifest["revision"]
        or crit["dwarf"]["spell"] != 59224
        or set(crit["rings"]) != {"7966", "7967"}
    ):
        raise ValueError(crit)
    line(f'const MOUNTAIN_CRIT:f64={1.+crit["dwarf"]["percent"]/100};')
    line("const RING_CRIT:&[(u32,f64)]=&[")
    for key, entry in crit["rings"].items():
        line(f'({int(key)},{1.+entry["percent"]/100}),')
    line("];")
    lining = json.loads((ROOT / "arcanoweave.json").read_text())
    if (
        lining["revision"] != manifest["revision"]
        or (lining["driver"], lining["proc"], lining["buff"])
        != (1283697, 1229511, 1229746)
        or any(lining[k] <= 0 for k in ("rate", "duration_ms", "primary"))
    ):
        raise ValueError(lining)
    line(
        f'pub const ARCANOWEAVE:(u32,u32,f64,u64,f64)=({lining["item"]},{lining["ilevel"]},{lining["rate"]},{lining["duration_ms"]},{float(lining["primary"])});'
    )
    glove = json.loads((ROOT / "voidclaw.json").read_text())
    if (
        glove["revision"] != manifest["revision"]
        or (glove["driver"], glove["spell"]) != (253793, 253797)
        or not (glove["rate"] > 0 and glove["damage"] > 0)
    ):
        raise ValueError(glove)
    line(
        f'pub const VOIDCLAW:(u32,u32,f64,f64)=({glove["item"]},{glove["ilevel"]},{glove["rate"]},{float(glove["damage"])});'
    )
    line("pub static TIER_SETS:&[tier::TierSet]=&[")
    for row in manifest["tier_sets"]:
        bonuses = [row["2"], row["4"]]
        if not all(i in spells for i in bonuses):
            raise ValueError(row)
        line(
            f'tier::TierSet{{spec:{row["spec"]},id:{row["id"]},season:{int(row["season"][3:])},name:{quoted(row["name"])},items:{row["items"]},bonuses:{bonuses}}},'
        )
    line("];")
    line("pub static SPELLS: &[Spell] = &[")
    for i, s in sorted(spells.items()):
        line(
            f'Spell{{id:{i},yards_per_second:{velocity(s["meta"])},real_ppm:{proc_rate(s["meta"])},max_stacks:{max_stacks(s["meta"])},proc_percent:{chance(s["meta"])},cost:{cost(s["meta"])},timing:{timing(s["meta"])},name:{quoted(s["name"])},effects:&['
        )
        for e in s["effects"]:
            op = classify(s, e)
            resource = e.get("resource", "")
            scale = divisor(manifest, e) if op == "Resource" else 1.0
            line(
                f'Effect{{delay_ms:{delay(e)},passive_scale:{passive_scale(s,e)},index:{e["index"]},id:{e["id"]},op:Op::{op},title:{quoted(e["title"])},value:{float(e["value"])},ap:{float(e.get("ap",0))},sp:{float(e.get("sp",0))},period:{float(e.get("period",0))},resource:{quoted(resource)},divisor:{scale},trigger:{e.get("trigger",0)},targets:&{e.get("targets",[])}}},'
            )
        line("]},")
    line("];\npub static TALENTS: &[Talent] = &[")
    for t in sorted(talents, key=lambda t: t["entry"]):
        if not t["spell"]:
            continue
        row = f'Talent{{tree:{t["tree"]},entry:{t["entry"]},choice:{str(t["kind"]==2).lower()},tiered:{str(t["kind"]==1).lower()},node:{t["node"]},spell:{t["spell"]},name:{quoted(t["name"])},specs:&{t["specs"]},granted:&{t["granted"]},hero:{t["hero"]},ranks:{t["ranks"]},overrides:&['
        for idx, c in t["curves"].items():
            if len(c["values"]) != t["ranks"]:
                raise ValueError(t)
            row += f'({idx},&{c["values"]}),'
        line(row + "]},")
    line("];")
    line("pub static SELECTORS: &[Talent] = &[")
    for t in sorted(talents, key=lambda t: t["entry"]):
        if t["tree"] == 4:
            line(
                f'Talent{{tree:4,entry:{t["entry"]},choice:true,tiered:false,node:{t["node"]},spell:0,name:"",specs:&{t["specs"]},granted:&[],hero:{t["hero"]},ranks:1,overrides:&[]}},'
            )
    line("];")
    # SimC generates nodes for the entire class, ordered by node ID.
    # Within each node the DBC order decides which choice index to use.
    nodes = {}
    for t in talents:
        if t["tree"] == 6:
            continue  # global Omnium nodes have their own import field
        (cls,) = {manifest["specs"][str(i)][0] for i in t["specs"]}
        nodes.setdefault(cls, {}).setdefault(t["node"], []).append(t["entry"])
    for cls, tree in sorted(nodes.items()):
        line(f"static NODES_{cls}: &[&[u32]] = &[")
        for _, entries in sorted(tree.items()):
            line(f"&{entries},")
        line("];")
    line("pub static SPECS: &[Spec] = &[")
    for spec, (cls, name) in manifest["specs"].items():
        spec = int(spec)
        ids = sorted(
            {b["spell"] for b in book if b["cls"] == cls and b["spec"] in (0, spec)}
        )
        heroes = sorted(
            t["hero"] for t in talents if t["tree"] == 4 and spec in t["specs"]
        )
        grants = sorted(
            (t["hero"], t["entry"])
            for t in talents
            if t["spell"] and spec in t["specs"] and spec in t["granted"]
        )
        (mastery,) = [
            b["spell"] for b in book if b["source"] == "mastery" and b["spec"] == spec
        ]
        line(
            f"Spec{{class:{cls},nodes:NODES_{cls},mastery:{mastery},id:{spec},name:{quoted(name)},book:&{ids},heroes:&{heroes},grants:&{grants}}},"
        )
    line("];")


if __name__ == "__main__":
    with open(sys.argv[1], "w") as out:
        emit(out)
