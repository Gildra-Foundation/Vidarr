"""Audit the local M70 source text and raw stat tables. No simulator is executed."""

from decimal import Decimal
from hashlib import sha256
from pathlib import Path
import re
import subprocess as sp
import sys

gaps = Path(__file__).resolve().parent.parent / "racial-gaps"
sys.path.insert(0, str(gaps))
import audit

engine = Path(sys.argv[1]).resolve()
rev = "18428cd3902412abc8ee274d19567d603e674e66"
refs = {
    p: s
    for s, p in (
        line.split() for line in (gaps / "reference.sha256").read_text().splitlines()
    )
}


def reference(name):
    raw = sp.check_output(["git", "show", rev + ":engine/" + name], cwd=engine)
    audit.require(sha256(raw).hexdigest() == refs[name], name)
    return raw.decode()


player = reference("player/player.cpp")
warrior = reference("class_modules/sc_warrior.cpp")
for line in (gaps / "static.sha256").read_text().splitlines():
    digest, name = line.split()
    audit.require(sha256((engine / name).read_bytes()).hexdigest() == digest, name)

dbc = engine / "dbc/generated"
spells, effects, _ = audit.extract(dbc)
power = (dbc / "power_type_data.inc").read_text()
caps = audit.rage_caps(power, effects)
audit.require(caps == (105, 136), "rage caps")
mind = effects[154746, 1]
audit.require(
    spells[154746][1] and mind[2] == "132" and mind[8] == "1" and Decimal(mind[7]) == 5,
    "passive",
)
initial = player.split("double compute_max_resource(")[1].split("return value;")[0]
audit.require(
    initial.index("base_multiplier")
    < initial.index("initial_multiplier")
    < initial.index("value = std::floor( value );"),
    "floor order",
)
audit.require(
    'get_passive_player_value( rt_mul, "resource_multiplier", rt )' in player,
    "multiplier",
)
recalc = player.split("void player_t::recalculate_resource_max(")[1].split(
    "// Sanity check"
)[0]
audit.require(
    "resources.temporary[ resource_type ]" in recalc
    and "resources.max[ resource_type ] *= resources.initial_multiplier" in recalc
    and "floor( resources." not in recalc,
    "dynamic",
)
hits = re.findall(r"recalculate_resource_max\( (\w+) \);", warrior)
audit.require(
    hits == ["RESOURCE_HEALTH"] * 6 and "STAT_MAX_RAGE" not in warrior, "warrior recalc"
)
stat_paths = re.findall(
    r"case STAT_MAX_RAGE:([^{}]*\{[^{}]*?)recalculate_resource_max\( r \);", player
)
audit.require(
    len(stat_paths) == 2 and all("RESOURCE_RAGE" in p for p in stat_paths),
    "temporary changes",
)
print(
    "Gnome M70 7 Expansive Mind 154746#1 aura",
    mind[2],
    "power",
    mind[8],
    "percent",
    mind[7],
)
print("initial caps with Overwhelming Rage off/on", *caps)
print(
    "temporary max-rage paths",
    len(stat_paths),
    "warrior direct recalculations",
    len(hits),
    set(hits),
)
