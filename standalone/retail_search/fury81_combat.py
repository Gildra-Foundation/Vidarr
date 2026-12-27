"""Fresh standalone SimC checks on one archived level-81 Thane, never the M52 donor."""

import argparse
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from .fury81_probe import profile
from .fury_build import Native
from .market_equipment import FIXTURES, fetch

SEED = 301901
SEED_SCREEN = 208451


def args(n, seed):
    return [
        f"iterations={n+1}",
        "max_time=120",
        "desired_targets=1",
        "vary_combat_length=0",
        "fixed_time=1",
        "threads=1",
        "deterministic=0",
        f"seed={seed}",
        "calculate_scale_factors=0",
        "report_details=1",
        "fight_style=Patchwerk",
        "json=report.json,version=2,full_states=0",
    ]


def run(binary, commands, n, seed):
    # The profile is read-only. Appended slot overrides are the sole changes.
    with TemporaryDirectory() as work:
        (Path(work) / "hero.simc").write_text(profile())
        result = subprocess.run(
            [binary, "hero.simc", *commands, *args(n, seed)],
            cwd=work,
            capture_output=True,
            timeout=180,
        )
        if result.returncode:
            raise ValueError(f"unverified purchase ({result.returncode})")
        report = json.loads((Path(work) / "report.json").read_bytes())
    if report["git_revision"] != "18428cd" or not report["no_networking"]:
        raise ValueError("unexpected simulator")
    sim = report["sim"]
    opts = sim["options"]
    expected = dict(
        iterations=n + 1,
        seed=seed,
        max_time=120,
        desired_targets=1,
        fixed_time=True,
        vary_combat_length=0,
        fight_style="Patchwerk",
        threads=1,
        optimal_raid=1,
    )
    if any(opts[k] != v for k, v in expected.items()):
        raise ValueError("settings drift")
    (p,) = sim["players"]
    if (p["level"], p["race"], p["specialization"], p["talents"]) != (
        81,
        "blood_elf",
        "Fury Warrior",
        profile().split("talents=")[1].splitlines()[0],
    ):
        raise ValueError("profile drift")
    gear = p["gear"]
    if len(gear) != 16 or any(
        v["unknown_bonus_count"]
        or not 1 <= v["ilevel"] <= 1000
        or not 0 <= v["required_level"] <= 81
        or v["required_profession_id"]
        or not v["content_tuning_known"]
        or not v["redirected_stats_known"]
        for v in gear.values()
    ):
        raise ValueError("unverified gear")
    dps = p["collected_data"]["dps"]
    if dps["count"] != n or not 0 < dps["mean"] < float("inf"):
        raise ValueError("missing fights")
    return dict(
        n=n,
        seed=seed,
        dps=dps["mean"],
        se=dps["mean_std_dev"],
        gear=gear,
        consumes={
            key: p[key]
            for key in ("potion", "flask", "food", "augmentation", "temporary_enchant")
        },
    )


def baseline(binary, folder, verify_catalog=False):
    result = run(binary, [], 2000, SEED)
    ids = set()
    for line in profile().splitlines():
        if ",id=" not in line:
            continue
        slot, encoded = line.split("=", 1)
        v = result["gear"][slot]
        if v["encoded_item"] != encoded:
            raise ValueError(f"wrong equipped slot {slot}")
        ids.add(v["id"])
    if len(ids) != 16:
        raise ValueError("incomplete profile")
    # Only public Item / ItemSparse facts are stored. No combat stats or account data.
    fixture = json.loads((FIXTURES / "fury81-equipment.json").read_bytes())
    if set(map(int, fixture["limits"])) != ids:
        raise ValueError("unexpected held items")
    if verify_catalog:
        sources, items = fetch(ids)
        limits = {str(i): [*items["Item"][i], *items["ItemSparse"][i]] for i in ids}
        if dict(sources=sources, limits=limits) != fixture:
            raise ValueError("public item table changed")
    result.update(fixture)
    (folder / "owned.json").write_text(json.dumps(result, separators=(",", ":")) + "\n")
    print("owned", result["dps"], result["se"])


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=lambda s: Path(s).resolve())
    p.add_argument("folder", type=Path)
    p.add_argument("--verify-catalog", action="store_true")
    a = p.parse_args()
    binary = Native.ENCHANTS.executable(a.root)
    Native.ENCHANTS.verify(binary)
    baseline(binary, a.folder, a.verify_catalog)
