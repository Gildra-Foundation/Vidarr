"""Replay a private complete control, comparing logical calls before any aliasing."""
import json
from pathlib import Path
import resource
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import forever_control as c
from combat_batches import Battles


def main():
    with Path(sys.argv.pop(1)).open() as f:
        next(f)
        rows = iter((g, v) for stage, g, v in json.loads(next(f)) if stage == "equipment")
    original = Battles.measure

    def check(self, gears, n, encounter=None):
        results = original(self, gears, n, encounter)
        g, v = next(rows)
        if [[x.proto() for x in gear] for gear in gears] != g or results != v:
            raise ValueError("logical requests changed")
        return results

    Battles.measure = check
    start = time.monotonic(), time.process_time()
    try:
        c.main()
    finally:
        Battles.measure = original
    if next(rows, None) is not None:
        raise ValueError("missing samples")
    print(json.dumps(dict(wall=time.monotonic()-start[0], cpu=time.process_time()-start[1]+c.combat_cpu(),
                          peak=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)))


if __name__ == "__main__":
    main()
