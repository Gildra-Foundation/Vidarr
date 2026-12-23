"""Generate controlled fixtures, then collect independent SimC references."""

from pathlib import Path
import json, re, subprocess, sys, concurrent.futures as cf

hero = Path("hero.simc").read_text()


def replace(data, slot, value):
    updated, n = re.subn("^" + slot + "=.*", slot + "=" + str(value), data, flags=re.M)
    assert n == 1
    return updated


def item(i, lvl):
    return f",id={i},ilevel={lvl}"


def cases():
    for name, lvl in [
        ("Elkardia", 139),
        ("Panda81", 145),
        ("Human90", 255),
        ("MID1", 289),
        ("MID2", 344),
    ]:
        base = hero
        if name == "Panda81":
            base = replace(
                replace(base, "race", "pandaren"), "off_hand", item(251255, 135)
            )
            base = replace(base, "finger2", item(249620, 130))
        elif name == "Human90":
            base = replace(replace(base, "race", "human"), "level", 90)
            base = re.sub(r",bonus_id=.*", ",ilevel=245", base)
        elif name.startswith("MID"):
            base = Path("inputs/" + name + ".simc").read_text()
        for case, ring, axe in [
            ("base", 0, 0),
            ("ritual", 248046, 0),
            ("light", 248047, 0),
            ("voodoo", 249621, 0),
            ("spine", 0, 249671),
            ("whirl", 0, 251117),
            ("light_whirl", 248047, 251117),
            ("voodoo_spine", 249621, 249671),
        ]:
            data = base
            if ring:
                data = replace(data, "finger1", item(ring, lvl))
            if axe:
                data = replace(data, "main_hand", item(axe, lvl))
            yield name + "-" + case, data


opts = "threads=1 fixed_time=1 max_time=300 vary_combat_length=0 optimal_raid=0 fight_style=Patchwerk potion=disabled flask=disabled food=disabled augmentation=disabled temporary_enchant=disabled".split()


def run(pair):
    i, (name, data) = pair
    f = folder / name
    f.with_suffix(".simc").write_text(data)
    path = f.with_suffix(".json")
    seed = 135710 + i
    cmd = [
        binary,
        str(f) + ".simc",
        *opts,
        "iterations=" + str(n + 1),
        "seed=" + str(seed),
        "json=" + str(path) + ",version=2",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode:
        print(name, res.stderr[:400], flush=True)
        return
    p = json.loads(path.read_text())["sim"]["players"][0]
    stats = p["collected_data"]["buffed_stats"]["stats"]
    ref = p["collected_data"]["dps"]
    assert ref["count"] == n
    print(name, p["level"], stats["attack_power"], round(ref["mean"], 1), flush=True)


if __name__ == "__main__":
    binary = sys.argv[1]
    folder = Path(sys.argv[2])
    folder.mkdir(exist_ok=True)
    n = int(sys.argv[3])
    with cf.ThreadPoolExecutor(6) as pool:
        list(pool.map(run, enumerate(cases())))
