"""Reconcile jewelry-specific auction permissions and mixed purchases."""

from collections import Counter
from hashlib import sha256
import json

from .fury90_gems import BUDGET, HOSTS, offers, quote
from .fury90_picker import emit, record
from .fury90_upgrade_ladder import Ladders, SHIFT

CATALOG = "a59d184d9824f0abef96fa025c68fc8c1c587a46e985c24e799c09c691d748f0"


class Market:
    def __init__(self, source, variants, ladders):
        self.ladders = ladders
        self.tags = {(slot, key): i + 1 for slot, key, i in source["hosts"]}
        self.gaps = {(slot, key): reason for slot, key, reason in source["gaps"]}
        eligible = {(p.slot, p.key) for p in variants if p.slot in HOSTS}
        if (
            len(self.tags) != len(source["hosts"])
            or len(self.gaps) != len(source["gaps"])
            or self.tags.keys() & self.gaps.keys()
            or self.tags.keys() | self.gaps.keys() != eligible
        ):
            raise ValueError("unaccounted jewelry hosts")
        for (slot, _), tag in self.tags.items():
            if not 1 <= tag <= len(ladders.groups) or any(
                v.slot != slot for v in ladders.groups[tag - 1]
            ):
                raise ValueError("unexpected enhancement group")

    def tag(self, p):
        if p.slot not in HOSTS:
            return 0
        # A host without verified rules can be bought bare. Its old
        # improvements leave and no new enhancement is assumed possible.
        return self.tags.get((p.slot, p.key), 1)

    def signature(self, picks):
        return sum(self.tag(p) << SHIFT[p.slot] for p in picks if p.slot in SHIFT)

    def complete(self, front, signature=None):
        best = None
        for p in front:
            upgrade = self.ladders.best(
                self.signature(p.picks) if signature is None else signature,
                BUDGET - p.cost,
            )
            if upgrade:
                score, choice = upgrade
                rank = (p.score + score, -p.cost - choice.cost)
                if best is None or rank > best[0]:
                    best = rank, p, choice
        return best

    def verify(self, plan, price):
        hosts, changed = self.ladders.hosts(self.signature(plan.picks))
        available = {v.key: v for group in hosts.values() for v in group}
        chosen = plan.enhancements
        if not chosen or not any(v.slot in changed for v in chosen.selected):
            raise ValueError("no incoming upgrades")
        if (
            any(available.get(v.key) != v for v in chosen.selected)
            or quote(chosen.selected, spent=price) != chosen
        ):
            raise ValueError("wrong final host or commodity price")


class Mixed:
    def __init__(self, root, out, weights, dps):
        raw = (root / "m82/gems/incoming.json").read_bytes()
        if sha256(raw).hexdigest() != CATALOG:
            raise ValueError("unreviewed incoming catalog")
        data = json.loads(raw)
        groups = [tuple(offers(g)) for g in data["groups"]]
        self.markets = {(r["snapshot"], r["realm"]): r for r in data["markets"]}
        if (
            data["version"] != 1
            or groups[0]
            or len(groups) > 255
            or len(self.markets) != 12
        ):
            raise ValueError("unknown jewelry catalog layout")
        self.regions = {
            s: Ladders(root, s, groups, weights, dps)
            for s in {key[0] for key in self.markets}
        }
        self.counts = Counter()
        self.rows = []
        self.out = out

    def market(self, scope, variants):
        market = Market(self.markets[scope], variants, self.regions[scope[0]])
        self.counts["hosts"] += len(market.tags)
        self.counts["gaps"] += len(market.gaps)
        return market

    def add(self, scope, plan, reasons):
        changed = {p.slot for p in plan.picks}
        if not plan.enhancements or not any(
            v.slot in changed for v in plan.enhancements.selected
        ):
            return False
        self.rows.append(
            dict(**record(scope, plan.commands, plan), reasons=sorted(reasons))
        )
        self.counts["count"] += 1
        self.counts["also_retained"] += any(
            v.slot not in changed for v in plan.enhancements.selected
        )
        self.counts["deep"] += len(plan.picks) > 2
        self.counts["repeated"] += len(
            {v.item for v in plan.enhancements.selected}
        ) < len(plan.enhancements.selected)
        return True

    def finish(self):
        path = self.out / "incoming.jsonl"
        with path.open("x") as f:
            for row in self.rows:
                emit(f, row)
        self.manifest = dict(self.counts, sha256=sha256(path.read_bytes()).hexdigest())
