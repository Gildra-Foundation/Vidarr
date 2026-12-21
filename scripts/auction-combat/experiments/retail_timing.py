"""GE03.11. Compare two causes of downtime using native SimC event logs."""
import argparse
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

ACTIONS = {
    "Warrior_Fury": "auto_attack/bloodthirst/raging_blow/whirlwind",
    "Mage_Fire": "fireball",
}


def simulate(spec, event, delay, *, targets=1, retarget=False):
    options = f",retarget={int(retarget)}" if event == "invulnerable" else ""
    profile = Path(os.environ["GILDRA_MID2_DIR"]) / f"MID2_{spec}.simc"
    binary = Path(os.environ["GILDRA_ROTATION_SIMC"]).resolve(strict=True)
    with TemporaryDirectory() as work:
        (Path(work) / "control.simc").write_text(
            "".join(line for line in profile.read_text().splitlines(True)
                    if not line.startswith("actions"))
        )
        return subprocess.run([
            binary, "control.simc", "iterations=1", "threads=1", "fixed_time=1",
            "max_time=30", "vary_combat_length=0", "seed=3241701", "log=1",
            "default_actions=0", f"actions={ACTIONS[spec]}", f"queue_lag={delay}",
            f"desired_targets={targets}", f"raid_events={event},first=10,cooldown=900,duration=6{options}",
        ], cwd=work, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            timeout=12, check=True).stdout


def measure(log, spec, event):
    casts, expires = [], []
    expected = [f"10.000 {event} (id=0) starts.", f"16.000 {event} (id=0) finishes."]
    for marker in expected:
        if log.count(marker) != 1:
            raise ValueError(f"unexpected event count: {marker}")
    if not re.search(r"^10\.000 MID2_\S+ is interrupted$", log, re.M):
        raise ValueError("no interruption")
    if not re.search(r"^30\.000 Player 'MID2_[^']+' leaves combat", log, re.M):
        raise ValueError("incomplete trace")
    for match in re.finditer(r"^(\d+\.\d+) Player 'MID2_[^']+' (.*)$", log, re.M):
        t, action = float(match[1]), match[2]
        cast = re.match(r"schedules execute for Action '([^']+)'", action)
        if cast and cast[1] in ACTIONS[spec].split("/") and cast[1] != "auto_attack":
            casts.append(t)
        if 10 <= t < 16 and action.startswith("loses Buff 'enrage'"):
            expires.append(t)
    if spec == "Warrior_Fury" and not expires:
        raise ValueError("no Enrage expiration during interruption")
    if len([t for t in casts if t < 10]) < 2 or any(10 <= t < 16 for t in casts):
        raise ValueError("unexpected action sequence")
    resume = next((t for t in casts if t >= 16), None)
    if event == "invulnerable" and not (resume and resume < 30):
        raise ValueError("no return to combat")
    return round(casts[1] - casts[0], 3), expires, resume


def measure_focus(log, spec, retarget):
    if "10.000 Fluffy_Pillow clears debuffs" not in log:
        raise ValueError("primary target debuffs not cleared")
    if not re.search(r"^10\.000 MID2_\S+ is interrupted$", log, re.M):
        raise ValueError("no interruption")
    if "16.000 invulnerable (id=0) finishes." not in log or "30.000 Player 'MID2_" not in log:
        raise ValueError("incomplete phase")
    if spec == "Mage_Fire" and "10.000 Player 'MID2_Mage_Fire_Sunfury' loses Buff 'casting'" not in log:
        raise ValueError("fireball not interrupted")
    for action in (["bloodthirst", "auto_attack_mh"] if spec == "Warrior_Fury" else ["fireball"]):
        hits = [(float(m[1]), m[2]) for m in re.finditer(
            rf"^(\d+\.\d+) Player 'MID2_[^']+' Action '{action}' \(\d+\) hits Enemy '([^']+)'", log, re.M)]
        before = [t for t, target in hits if t < 10 and target == "Fluffy_Pillow"]
        during = [(t, target) for t, target in hits if 10 <= t < 16]
        after = [(t, target) for t, target in hits if 16 <= t < 30]
        if not before or not after or bool(during) != retarget:
            raise ValueError(f"{action} unexpected phase coverage: {hits}")
        if not retarget and any(target != "Fluffy_Pillow" for _, target in after):
            raise ValueError(f"{action} lost primary focus")
        if any(target == "Fluffy_Pillow" for _, target in during):
            raise ValueError(f"{action} hit an invulnerable target")
        print(spec, action, "retarget", retarget, "during", during[:1], "after", after[0], "last", after[-1])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--logs", type=Path, help="Reuse recorded logs instead of running SimC")
    parser.add_argument("--focus", action="store_true", help="Check primary target and auto attacks with eight enemies")
    args = parser.parse_args()
    for spec in ACTIONS:
        if args.focus:
            for retarget in (False, True):
                log = ((args.logs / f"rot-phase-{spec}-{int(retarget)}.log").read_text()
                       if args.logs else simulate(spec, "invulnerable", "0.005", targets=8, retarget=retarget))
                measure_focus(log, spec, retarget)
            continue
        for event, prefix in [("stun", "rot-ge0311"), ("invulnerable", "rot-inv")]:
            gaps = []
            for delay in ("0.005", "0.300"):
                log = ((args.logs / f"{prefix}-{spec}-{delay}.log").read_text()
                       if args.logs else simulate(spec, event, delay))
                gap, expires, resume = measure(log, spec, event)
                print(spec, event, delay, "gap", gap, "enrage", expires, "resume", resume)
                gaps.append(gap)
            if gaps[1] <= gaps[0]:
                raise ValueError("queue delay did not increase the initial gap")


if __name__ == "__main__":
    main()
