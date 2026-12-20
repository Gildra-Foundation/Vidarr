"""Private calibration-only probe reuse. Simulated input masks need a reader audit."""
from pathlib import Path
import json
import resource
import sys
import time
from equivalence import actor, key, forever
from dependencies import inactive
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import forever_samples


def project(req):
    player = actor(req)
    bonus = player.get("bonusStats")
    if bonus and set(bonus) == {"stats"} and len(bonus["stats"]) == 39:
        changes = {i for i, v in enumerate(bonus["stats"]) if v}
        if changes and changes <= inactive(player["class"], True):
            try:
                del player["bonusStats"]
                return key(req)
            finally:
                player["bonusStats"] = bonus
    return key(req)


def schedule(rows, active):
    seen = {}
    keep, mapping = [], []
    for i, row in enumerate(rows):
        k = project(row) if active else key(row)
        if k not in seen:
            seen[k] = len(keep)
            keep.append(i)
        mapping.append(seen[k])
    return keep, mapping


def cpu():
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return time.process_time()+usage.ru_stime+usage.ru_utime


def trial(rows, expected, binary, active):
    start = time.monotonic(), cpu()
    keep, mapping = schedule(rows, active)
    batch = [("probe", 48, key(rows[i]).encode()+b"\n") for i in keep]
    _, responses = forever_samples.measure(binary, batch)
    if [responses[i] for i in mapping] != expected:
        raise ValueError("calibration changed")
    print(json.dumps(dict(active=active, calls=len(keep), fights=48*len(keep),
                          wall=time.monotonic()-start[0], cpu=cpu()-start[1],
                          peak=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)), flush=True)


if __name__ == "__main__":
    requests = [(req, s) for stage, req, s in forever(Path(sys.argv[1]))
                if stage in ("weights", "weaponWeights") and len(s) == 48]
    if len(requests) != 170:
        raise ValueError("original control required")
    rows, expected = zip(*requests)
    for i in range(5):
        for side in (i % 2, 1-i % 2):
            trial(rows, list(expected), Path(sys.argv[2]), side)
