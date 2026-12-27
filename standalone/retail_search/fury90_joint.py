"""Generate and validate the joint stage from this invocation's first-pass fights."""

from collections import Counter
from hashlib import sha256

from .fury90_import import SLOTS
from .fury90_inputs import inventory
from .fury90_picker import emit, record
from .fury_report import write


def augment(root, out, groups, first, exe, *, mixed=None):
    from .fury90_knapsack import plan

    path = out / "additional.jsonl"
    extra = {}
    scopes = set()
    counts = Counter()
    coverage = []
    with path.open("x") as f:
        for scope, base, offers in inventory(root):
            if scope in scopes:
                raise ValueError("duplicate market")
            scopes.add(scope)
            old = groups[scope]
            per_slot = {r["slotType"]: r for r in base}
            if len(base) != len(SLOTS) or per_slot.keys() != SLOTS.keys():
                raise ValueError("missing retained host")
            base = [per_slot[s] for s in SLOTS]
            market = mixed.market(scope, offers) if mixed else None
            proposals, stats = plan(base, offers, old, first, exe, market)
            if len(stats) != 120:
                raise ValueError("missing slot pairs")
            coverage.extend(
                dict(snapshot=scope[0], realm=scope[1], **row) for row in stats
            )
            for key, (outfit, reasons) in proposals.items():
                if key in old:
                    if old[key].cost > outfit.cost:
                        raise ValueError("nonminimal first pass receipt")
                    continue
                incoming = mixed and mixed.add(scope, outfit, reasons)
                outfit.verify(root, scope, base, catalog=market if incoming else None)
                if key != outfit.commands or not outfit.picks:
                    raise ValueError("invalid joint proposal")
                old[key] = outfit
                if key not in first:
                    extra.setdefault(key, outfit)
                if incoming:
                    continue
                emit(f, dict(**record(scope, key, outfit), reasons=sorted(reasons)))
                counts["count"] += 1
                counts["mixed"] += bool(outfit.enhancements)
                counts["deep"] += len(outfit.picks) > 2
                counts["fallback"] += any(p.item is None for p in outfit.picks)
    if scopes != groups.keys() or not counts["count"]:
        raise ValueError("no complete joint results")
    if mixed:
        mixed.finish()
    write(out / "coverage.csv", coverage)
    return extra, dict(
        **counts, jobs=len(extra), sha256=sha256(path.read_bytes()).hexdigest()
    )
