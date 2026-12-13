"""Check role simulator fight vectors on exported armory inputs, without logging gear."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time


def measure(binary, armory, folder):
    args = [
        str(Path(binary).resolve()), "local_json=profile,spec=specializations,equipment=equipment",
        "iterations=750", "max_time=120", "desired_targets=1", "vary_combat_length=0",
        "fixed_time=1", "threads=1", "deterministic=1", "calculate_scale_factors=0",
        "report_details=1", "fight_style=Patchwerk", "json=out,version=2,full_states=0",
        "talents=" + armory["activeTalentLoadout"], "role=tank", "enemy=GearTest",
        "actions=auto_attack,damage=275000,attack_speed=2/spell_nuke,damage=375000,cooldown=4",
        "seed=31459", "buff_uptime_timeline=0", "buff_stack_uptime_timeline=0",
    ]
    (folder / "out").unlink(missing_ok=True)
    start = time.monotonic()
    subprocess.run(args, cwd=folder, capture_output=True, timeout=90, check=True)
    elapsed = time.monotonic() - start
    data = json.loads((folder / "out").read_bytes())["sim"]["players"][0]["collected_data"]
    metrics = {k: data[k] for k in ("gildra_tank_rates_v1", "dtps", "aps", "hps", "dps")}
    metrics["deaths"] = data.get("deaths")
    if len(metrics["gildra_tank_rates_v1"]) != 749:
        raise ValueError("Missing fight samples")
    return metrics, round(elapsed, 3)


def compare(old, new, *paths):
    if not paths:
        raise ValueError("Provide armory JSON paths after the two executable paths")
    for path in paths:
        armory = json.loads(Path(path).read_bytes())["armory"]
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for key in ("profile", "specializations", "equipment"):
                (folder / key).write_text(json.dumps(armory[key]))
            baseline = None
            times = []
            for binary in (old, new, new, old):
                metrics, elapsed = measure(binary, armory, folder)
                if baseline is not None and metrics != baseline:
                    raise ValueError("Role metrics changed")
                baseline = metrics
                times.append(elapsed)
            print(json.dumps(dict(spec=armory["activeSpecializationId"], secondsABBA=times)), flush=True)


if __name__ == "__main__":
    compare(*sys.argv[1:])
