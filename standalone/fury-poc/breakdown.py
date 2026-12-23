"""Compare damage sources in the two Elkardia cases at fixed weapon."""

from pathlib import Path
import json, sys, subprocess, csv
from trials import cases

inputs = json.loads(Path("inputs/stats.json").read_text())


def walk(items):
    for a in items:
        yield a
        yield from walk(a.get("children", []))


def group(k):
    for prefix, label in [
        ("rampage", "Rampage"),
        ("bloodbath_dot", "BloodbathDot"),
        ("bloodbath", "Bloodbath"),
        ("bloodthirst", "Bloodthirst"),
        ("raging_blow", "RagingBlow"),
        ("crushing_blow", "CrushingBlow"),
        ("odyns_fury", "OdynsFury"),
        ("execute", "Execute"),
        ("deep_wounds", "DeepWounds"),
        ("auto_attack_mh", "MeleeMH"),
        ("auto_attack_oh", "MeleeOH"),
        ("lightning_strike", "Lightning"),
        ("charge_impact", "Charge"),
    ]:
        if k.startswith(prefix):
            return label


out = {}
for i, (k, _) in enumerate(cases()):
    if k not in ["Elkardia-whirl", "Elkardia-light_whirl"]:
        continue
    p = json.loads((Path(sys.argv[1]) / (k + ".json")).read_text())["sim"]["players"][0]
    res = subprocess.check_output(
        [sys.argv[2], "10000", str(417110 + i), *map(str, inputs[k])], text=True
    )
    d = {line.split()[0]: [0, float(line.split()[2])] for line in res.splitlines()[:-2]}
    for a in walk(p["stats"]):
        v = a.get("actual_amount", {}).get("mean", 0) / 300
        if v:
            d[group(a["name"])][0] += v
    assert (
        abs(sum(v[0] for v in d.values()) - p["collected_data"]["dps"]["mean"]) < 0.01
    )
    out[k] = d
a, b = out.values()
with open("breakdown.csv", "w", encoding="utf-8-sig", newline="") as f:
    w = csv.writer(f, lineterminator="\n")
    w.writerow(
        [
            "Источник",
            "SimC оружие",
            "Rust оружие",
            "SimC оружие + кольцо",
            "Rust оружие + кольцо",
            "Изменение SimC",
            "Изменение Rust",
            "Ошибка изменения",
        ]
    )
    for k in a:
        x, y = [b[k][i] - a[k][i] for i in [0, 1]]
        w.writerow([k, *[round(v, 2) for v in [*a[k], *b[k], x, y, y - x]]])
