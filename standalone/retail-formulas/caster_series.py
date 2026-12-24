"""Duration and haste controls without gear procs or selected talents."""

from concurrent.futures import ThreadPoolExecutor
import csv
import json
from pathlib import Path
import re
import subprocess
import tempfile
from caster_reference import ms
from source import REVISION

N = 16000
SEED = 368000000
SPELLS = {
    63: ("mage", "fire", "fireball", 133),
    258: ("priest", "shadow", "mind_blast", 8092),
    265: ("warlock", "affliction", "shadow_bolt", 686),
    266: ("warlock", "demonology", "shadow_bolt", 686),
    64: ("mage", "frost", "frostbolt", 116),
}
CASES = [(spec, h) for spec in SPELLS for h in (0, 800, 1561, 2000)]


def measure(sim, i):
    spec, h = CASES[i]
    cls, tree, action, spell = SPELLS[spec]
    args = [
        sim,
        cls + "=Probe",
        "level=90",
        "race=dwarf",
        "spec=" + tree,
        "gear_intellect=2600",
        "gear_crit_rating=800",
        f"gear_mastery_rating={800 if spec == 64 else 0}",
        f"gear_haste_rating={h}",
        "gear_versatility_rating=123",
        "temporary_enchant=disabled",
        "actions.precombat=snapshot_stats",
        "actions=" + action,
        "threads=1",
        "max_time=40",
        "vary_combat_length=0",
        "fixed_time=1",
        "optimal_raid=0",
        "food=disabled",
        "flask=disabled",
        "potion=disabled",
        "augmentation=disabled",
        "queue_lag=0",
        "distance=30",
    ]
    log = subprocess.run(
        [*args, "iterations=1", "seed=3", "debug=1"],
        capture_output=True,
        check=True,
        text=True,
    ).stdout
    hits = re.findall(
        r"^([\d.]+) "
        + re.escape(
            f"Player 'Probe' Action '{action}' ({spell}) hits Enemy 'Fluffy_Pillow' for "
        )
        + r"([\d.]+) \w+ damage \((hit|crit)\)",
        log,
        re.M,
    )
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "series.json"
        subprocess.run(
            [*args, f"iterations={N+1}", f"seed={SEED+i}", f"json2={report}"],
            check=True,
            capture_output=True,
        )
        doc = json.loads(report.read_text())
    actor = doc["sim"]["players"][0]
    (source,) = [s for s in actor["stats"] if s["name"] == action]
    if (
        not hits
        or doc["git_revision"] != REVISION
        or doc["sim"]["options"]["seed"] != SEED + i
        or actor["collected_data"]["dps"]["count"] != N
    ):
        raise ValueError("Invalid control")
    return [
        spec,
        h,
        SEED + i,
        source["actual_amount"]["mean"] / 40,
        source["num_executes"]["mean"],
        *[f"{ms(t)},{result},{value}" for t, value, result in hits],
    ]


if __name__ == "__main__":
    import sys

    with ThreadPoolExecutor(4) as pool:
        rows = list(pool.map(lambda i: measure(sys.argv[1], i), range(len(CASES))))
    with Path("tests/caster_series.tsv").open("w") as out:
        writer = csv.writer(out, delimiter="\t", lineterminator="\n")
        writer.writerow("spec haste seed direct_dps executes impacts".split())
        writer.writerows(rows)
