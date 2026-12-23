"""Generate the Rust input from SimC's DBC and precombat profile only."""

import hashlib, json, re, subprocess, sys, tempfile
from pathlib import Path

sim, src = sys.argv[1:]
if (
    hashlib.sha256(Path("hero.simc").read_bytes()).hexdigest()
    != "cfe04d327a061653c7560daf6d62889e5ca083b524e5bf0d4f1cb633b19fceb7"
):
    raise ValueError("Only the reviewed level 81 Mountain Thane profile is supported")
src = Path(src)
dbc = src / "engine/dbc/generated"
ids = [
    23881,
    335096,
    113344,
    96103,
    85384,
    335098,
    335100,
    280849,
    163558,
    262115,
    385060,
    385061,
    435791,
    184707,
    184709,
    201364,
    201363,
    184367,
    1719,
    184362,
    85288,
    335097,
    5308,
    385059,
    392936,
    152278,
    262231,
    392792,
    392931,
    434969,
    1265403,
    1269309,
    1269310,
    1269349,
    383295,
    137050,
    436152,
    437118,
    437121,
    437134,
    52437,
    76856,
    100,
    1265399,
    280721,
    396749,
    107574,
    386196,
    385062,
    206315,
    384124,
    126664,
]


def run(*args):
    return subprocess.check_output([sim, *args], text=True, stderr=subprocess.PIPE)


q = run("spell_query=" + "|".join("spell.id=" + str(i) for i in ids))
assert "18428cd" in q
sp = {int(re.search(r"id=(\d+)", x)[1]): x for x in q.split("Name             : ")[1:]}
with tempfile.TemporaryDirectory() as td:
    t = Path(td)
    run(
        "hero.simc",
        "iterations=1",
        "max_time=2",
        "debug=1",
        "optimal_raid=0",
        "potion=disabled",
        "food=disabled",
        "augmentation=disabled",
        "temporary_enchant=disabled",
        "flask=disabled",
        "output=" + str(t / "debug"),
        "json=" + str(t / "stats") + ",version=2",
    )
    log = (t / "debug").read_text().split("Precombat begins", 1)[0]
    p = json.loads((t / "stats").read_text())["sim"]["players"][0]
    stats = p["collected_data"]["buffed_stats"]["stats"]
    weapons = [p["gear"][h + "_hand"]["gildra_weapon"] for h in ("main", "off")]
assert p["level"] == 81


def field(i, key):
    return float(re.search("^" + key + r" +: ([.\d]+)", sp[i], re.M)[1])


def effect(i, k):
    v = float(re.findall(r"Base Value: ([-.\d]+)", sp[i])[k - 1])
    rank = re.search(
        rf"multiplying talent .*?spell_id={i},.*?\(index={k}\).*?new=([-.\d]+)", log
    )
    if rank:
        v = float(rank[1])
    return modified(i, "eff#" + str(k), v)


def modified(i, key, default, mul=False):
    target = rf"\({i}\)" if i else "Player '[^']+'"
    rows = re.findall(
        rf"modifying .*?{target} {key} by .*?now=([-.\d]+)\[.*?/([.\d]+)%", log
    )
    if not rows:
        return default
    return float(rows[-1][1]) / 100 if mul else float(rows[-1][0])


def multiplier(i, key):
    return modified(i, key, 1, True)


def coefficient(i, index=0):
    return float(re.findall(r"AP Coefficient: ([.\d]+)", sp[i])[index])


scale = (dbc / "sc_scale_data.inc").read_text().split("__combat_ratings[")[1]


def rating(name):
    block = scale.split("// " + name + "\n")[1].split("}")[0]
    return float(re.findall(r"\d+\.\d+", block)[p["level"] - 1])


rows = {
    int(v[0]): list(map(float, v))
    for line in (dbc / "expected_stat.inc").read_text().splitlines()
    if len(v := re.findall(r"\d+(?:\.\d+)?", line)) == 8
}
level = p["level"]
armor = rows[level + 3][3]
k = rows[level][6]
strength = float(
    re.search(r"Player 'Fury81' generic initial stats: +Str=(\d+)", log)[1]
)
power = (strength + stats["armor"] * effect(384124, 2) / 100) * multiplier(
    0, "strength_armor_type_multiplier"
)
assert int(power) == stats["attack_power"]
c = dict(
    AP=power,
    CHARGE=coefficient(126664),
    HASTE=stats["haste_rating"] / rating("Haste - Melee") / 100,
    CRIT=0.05
    + modified(0, "all_crit", 0)
    + stats["crit_rating"] / rating("Crit - Melee") / 100,
    VERS=stats["versatility_rating"] / rating("Versatility - Damage Done") / 100,
    MASTERY=(8 + stats["mastery_rating"] / rating("Mastery"))
    * float(
        re.search(
            r"([.\d]+)\*mastery with condition from Mastery: Unshackled Fury", log
        )[1]
    )
    / 100,
    ARMOR=k / (k + armor),
    AUTO=multiplier(0, "auto_attack_multiplier") * (1 + effect(386196, 1) / 100),
    POWER=float(
        re.search(
            r"WEAPON_POWER_COEFFICIENT = (\d+)",
            (src / "engine/action/attack.hpp").read_text(),
        )[1]
    ),
)
c["MASTERY_UNIT"] = c["MASTERY"] / (8 + stats["mastery_rating"] / rating("Mastery"))
for key in ["haste", "crit", "mastery", "versatility"]:
    v = c["VERS" if key == "versatility" else key.upper()]
    assert abs(v - stats[key + "_pct"]) < 1e-5, (key, v, stats[key + "_pct"])
for name, w in zip(["MH", "OH"], weapons):
    c[name] = w["dps"]
    c[name + "S"] = w["speedSeconds"]
    c[name + "AVG"] = (w["minDamage"] + w["maxDamage"]) / 2
for i in [23881, 5308, 385059, 1719]:
    c["CD" + str(i)] = field(i, "Cooldown")
for i in [184362, 113344, 262115, 385060, 1269349, 1265403, 52437, 437121, 1265399]:
    c["D" + str(i)] = field(i, "Duration")
for i in [113344, 262115, 385060]:
    c["T" + str(i)] = float(re.search("every ([.0-9]+) seconds", sp[i])[1])
c.update(
    GCD=field(23881, "GCD"),
    RB_CD=float(re.search(r"\((\d+) seconds cooldown", sp[85288])[1]),
    CHARGES=modified(85288, "charges", 1),
    COST=field(184367, "Resource"),
    RECK=modified(1719, "duration", field(1719, "Duration") * 1000) / 1000,
    SUDDEN=field(280721, "Real PPM"),
    REFUND=field(392792, "Proc Chance") / 100,
    BURST=field(437118, "Proc Chance") / 100,
)
for i, ks in {
    206315: [2, 3],
    23881: [2, 3],
    85288: [1, 2],
    5308: [3],
    385059: [5],
    392936: [1, 2],
    1719: [1, 3, 4, 13],
    184362: [5],
    392792: [2],
    1269309: [1, 2],
    1269310: [2],
    1269349: [1],
    383295: [2],
    434969: [1, 2],
    437134: [2, 3],
    437121: [2, 3],
    436152: [1],
    152278: [3],
    262231: [3],
    1265399: [1],
    1265403: [1],
    392931: [1],
    107574: [1],
    100: [2],
}.items():
    for j in ks:
        c[f"E{i}_{j}"] = effect(i, j)
c["SD_ICD"] = float(re.search(r"Internal Cooldown: ([.0-9]+)", sp[280721])[1])
for i in [184709, 201364, 201363]:
    c["DELAY" + str(i)] = (
        float(re.search(rf"Delay: (\d+)_ms .*Trigger Spell: {i}", sp[184367])[1]) / 1000
    )
out = ["// Generated by extract.py, SimC 18428cd."] + [
    f"#[allow(dead_code)] const {n}:f64={float(v)};" for n, v in c.items()
]
for name, i in zip(
    "BT BB DOT RB RO CB CO EX EO DW OD OO LS R1 R2 R3 R4 OD2 BLEED".split(),
    ids[:17] + [385062, 385060],
):
    periodic = name in ("DOT", "DW", "BLEED")
    a = coefficient(i, int(name == "BLEED")) * multiplier(
        i, "periodic_damage" if periodic else "direct_damage"
    )
    out.append(
        f"#[allow(dead_code)] const {name}:Spell=Spell({a},{float(modified(i,'crit',0))},{float(multiplier(i,'crit_bonus'))});"
    )
# Specialize the single-target APL for this build. Reject unrecognized predicates.
rules = []
conditions = {
    "": "Any",
    "buff.enrage.remains<gcd|rage>=100": "Urgent",
    "buff.recklessness.up&buff.fury_mid2_4pc_crit.stack<2": "Reck",
    "buff.recklessness.up": "Reck",
    "talent.deep_wounds": "Any",
    "buff.hack_and_slash.up": None,
}
apl = (src / "ActionPriorityLists/default/warrior_fury.simc").read_text()
for line in re.findall(r"^actions\.thane\+?=/?(.+)$", apl, re.M):
    name, _, expr = line.partition(",if=")
    if name in ["avatar", "thunder_blast", "thunder_clap", "recklessness"]:
        continue
    cond = conditions[expr]
    if cond:
        rules.append("(" + name.title().replace("_", "") + "," + cond + ")")
out.append("#[allow(dead_code)] const RULES:&[(Action,Cond)]=&[" + ",".join(rules) + "];")
Path("model.rs").write_text("\n".join(out) + "\n")
