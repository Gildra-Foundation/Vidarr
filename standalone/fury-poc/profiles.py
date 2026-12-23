"""Compile precombat inputs for the two reviewed talent strings. No combat samples."""

import re, subprocess, sys, math, hashlib
from pathlib import Path
from offline import BUILD, arguments
from trials import cases


def talents(data):
    return re.search(r"^talents=(.+)$", data, re.M)[1]


def compile_profile(sim, name, data, *, coefficients=None):
    from snapshot import snapshot

    stats, gear, log = snapshot(name, data, details=True)
    choice = int(re.search(r"adding selection talent .*node=99852 entry=(\d+)", log)[1])
    tree = {123392: "thane", 123389: "slayer"}[choice]
    reviewed = {
        "thane": "846aa469bfabe8d119b9af6d2ea6fd0986c94c13759e7545e5c14bc21f87fe5c",
        "slayer": "060615942ca179a17cae9382627d9dfc81f874694f0d726f020830a69e6bacab",
    }
    if hashlib.sha256(talents(data).encode()).hexdigest() != reviewed[tree]:
        raise ValueError("unreviewed talent ranks")
    if tree == "thane":
        return tree, stats, {}
    if not re.search(r"^level=90$", data, re.M):
        raise ValueError("Slayer requires level 90")
    drivers = list(
        map(
            int,
            re.findall("Initializing item-based special effect .*?driver=(\\d+)", log),
        )
    )
    scales = (Path(sys.argv[2]) / "engine/dbc/generated/sc_scale_data.inc").read_text()

    def ratings(slot_type):
        table = (
            scales.split("__combat_ratings_mult_by_ilvl")[1]
            .split(f"// {slot_type} Multiplier")[1]
            .split("}")[0]
            .split("{")[1]
        )
        return [float(x) for x in re.sub("//.*", "", table).split(",") if x.strip()]

    cr = ratings("Trinket")
    jewelry = ratings("Jewelry")
    points = (
        Path(sys.argv[2]) / "engine/dbc/generated/rand_prop_points.inc"
    ).read_text()
    epic = {
        int(lvl): float(budget)
        for lvl, budget in re.findall(r"\{\s*(\d+),[^{}]*?\{\s*([0-9.]+)f", points)
    }
    cache = {} if coefficients is None else coefficients

    def effect(spell, slot, j=1):
        level = gear[slot]["ilevel"] if slot else 90
        if spell in (1236721, 1236728, 1297652, 1297382, 1245054):
            level = 90
        if spell == 1288183:
            level = 289
        key = f"{spell}@{level}"
        if key not in cache:
            raw = subprocess.check_output(
                [sim, f"spell_query=spell.id={spell}@{level}"], text=True
            )
            if BUILD not in raw:
                raise ValueError("wrong SimC build")
            if spell == 1245054:
                cache[key] = [
                    float(re.search(r"coefficient=([0-9.]+)", raw)[1])
                    * epic[level]
                    * cr[level - 1]
                ]
            else:
                cache[key] = [
                    float(x) for x in re.findall("Scaled Value: ([-.0-9]+)", raw)
                ]
        value = cache[key][j - 1]
        # spell_query already includes the trinket rating multiplier for
        # item scaling. Hunt caps its item budget at 90, unlike enchants.
        if spell == 1317582:
            value *= jewelry[level - 1] / cr[level - 1]
        elif spell in (
            1236721,
            1236728,
            1297652,
            1297382,
        ) or (spell == 1288183 and j == 3):
            value *= cr[level - 1]
        return value

    params = {}
    for spell, slot in [
        (1256896, "trinket1"),
        (1251822, "trinket2"),
        (1297760, "trinket1"),
        (1291728, "trinket2"),
        (1291718, "main_hand"),
        (1245054, "off_hand"),
        (1297382, "off_hand"),
        (1236721, "main_hand"),
        (1236728, "off_hand"),
        (1297652, "main_hand"),
        (1283697, "wrists"),
        (1307906, "legs"),
        (1317582, "neck"),
        (253793, "hands"),
    ]:
        if spell not in drivers:
            continue
        params[spell] = effect(
            253797 if spell == 253793 else spell, slot, 2 if spell == 1297382 else 1
        )
        if spell in (1307906, 1317582):
            params[spell * 10 + 2] = effect(spell, slot, 2)
        if spell == 1297760:
            params[1305374] = effect(spell, slot, 2)
            params[1305376] = effect(spell, slot, 3)
        if spell == 1291718:
            params[1306639] = effect(spell, slot, 2)
        if spell == 1297652:
            params[spell] *= drivers.count(spell)
    for spell in [1264877, 1264878, 1296645, 1296646]:
        if f"({spell}) eff#" in log:
            for j in (1, 2, 3):
                params[spell * 10 + j] = effect(spell, None, j)
    omnium = re.search(r"^omnium_talents=(.+)$", data, re.M)
    if omnium:
        if set(omnium[1].split("/")) != set(
            "136822:1/136823:1/136817:1/136818:1/136814:1".split("/")
        ):
            raise ValueError("unreviewed rune combination")
        params[1279599] = (
            math.floor(effect(1288183, None)) / 100 * effect(1286970, None, 2)
        )
        params[1279612] = (
            math.floor(effect(1288183, None, 3)) / 100 * effect(1287771, None, 2)
        )
    mods = re.findall(r"all_crit_damage_multiplier by .*?now=.*?\[.*?/([.0-9]+)%", log)
    params[0] = float(mods[-1]) / 100 if mods else 1.0
    return tree, stats, params


if __name__ == "__main__":
    for key, data in cases():
        if key in ("Elkardia-base", "MID1-base", "MID2-base"):
            print(key, *arguments(compile_profile(sys.argv[1], key, data)))
