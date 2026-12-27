"""Equipment-aware planning shared between the hybrid and SimC combat paths."""

from hashlib import sha256
import json

from .fury90_basket_rank import propose, response
from .fury90_basket_check import COUNT
from .fury90_outfits import Outfit
from .fury90_picker import emit, record
from .fury_report import write


def extend(root, out, groups, jobs, weights):
    """Offer the strongest distinct projected baskets before planning gear changes.

    Keep the immutable M82 manifest separate. Every new command is passed to the
    same combat engine as any other gear change, even on the full SimC path.
    """
    cache = {}
    n = 0
    before = len(jobs)
    path = out / "baskets.jsonl"
    with path.open("x") as stream:
        for scope, plans in groups.items():
            snapshot = scope[0]
            if snapshot not in cache:
                cache[snapshot] = [
                    Outfit((), (), choice)
                    for _, choice in propose(root, snapshot, weights, COUNT)
                ]
            for plan in cache[snapshot]:
                k = plan.commands
                if k in plans:
                    if plans[k].cost != plan.cost:
                        raise ValueError("unmatched enhancement prices")
                    continue
                plan.verify(root, scope, ())
                plans[k] = plan
                jobs.setdefault(k, plan)
                emit(stream, record(scope, k, plan))
                n += 1
    return dict(
        count=n, jobs=len(jobs) - before, sha256=sha256(path.read_bytes()).hexdigest()
    )


def prepare(root, out, groups, jobs, planner, workers, *, expected=False):
    axes = list(response(out, planner, workers, expected=expected))
    write(out / "axes.csv", axes)
    weights = tuple(r["milli_dps"] for r in axes)
    return extend(root, out, groups, jobs, weights), weights, axes[0]["base"]


def retain(top, groups):
    """Give complete baskets the same second-stage precision despite short-run noise."""
    for scope, plans in groups.items():
        for key, p in plans.items():
            if not p.picks and p.enhancements and len(p.enhancements.parts) > 1:
                top[scope].setdefault(key, p)


def check_receipts(root):
    folder = root / "picker"
    spec = json.loads((folder / "run.json").read_bytes())["incoming"]
    raw = (folder / "incoming.jsonl").read_bytes()
    checks = (folder / "incoming-receipts.jsonl").read_bytes().splitlines()
    if sha256(raw).hexdigest() != spec["sha256"] or len(checks) != spec["count"]:
        raise ValueError("missing incoming receipt confirmations")
    for i, (line, check) in enumerate(zip(raw.splitlines(), checks, strict=True)):
        if json.loads(check) != dict(
            index=i, receipt=sha256(line).hexdigest(), total=json.loads(line)["total"]
        ):
            raise ValueError("independent incoming receipt mismatch")
