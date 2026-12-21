"""Private, offline end-to-end ceiling for the two previously audited necks."""
import json
from pathlib import Path
import resource
import sys
import time

from equivalence import actor, key


def group(req):
    items = actor(req)["equipment"]["items"]
    if items[1] != {"id": 12034, "randomSuffix": 12725}:
        return key(req)
    old = items[1]
    try:
        items[1] = dict(old, id=12025)
        return key(req)
    finally:
        items[1] = old


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    import forever_control as c
    reference = Path(sys.argv.pop(1))
    trial = int(sys.argv.pop(1))
    records = json.loads(reference.read_bytes().splitlines()[1])
    expected = {}
    groups = {}
    for stage, batch, results in records:
        if stage in ("profile", "equipment"):
            continue
        for req, scores in zip(batch, results, strict=True):
            if groups.setdefault(group(req), scores) != scores:
                raise ValueError("ambiguous state")
            expected[key(req)] = scores
    del records, groups
    original = c.Meter.score_many
    seen = {}
    hits = saved = 0

    def meter(self, requests):
        nonlocal hits, saved
        if self.stage == "profile":
            return original(self, requests)
        pending = {}
        order = []
        for req in requests:
            k = group(req) if trial else key(req)
            if k not in seen and k not in pending:
                pending[k] = req
            else:
                hits += 1
                saved += req["simOptions"]["iterations"]
            order.append(k)
        if pending:
            seen.update(zip(pending, original(self, list(pending.values())), strict=True))
        result = [seen[k] for k in order]
        for request, scores in zip(requests, result, strict=True):
            if scores != expected[key(request)]:
                raise ValueError("wrong samples")
        return result

    c.Meter.score_many = meter
    start = time.monotonic(), time.process_time()
    c.main()
    print(json.dumps(dict(trial=trial, hits=hits, saved=saved, wall=time.monotonic()-start[0],
                          cpu=time.process_time()-start[1]+c.combat_cpu(),
                          peak=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)))


if __name__ == "__main__":
    main()
