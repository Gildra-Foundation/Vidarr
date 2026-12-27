"""Generate one auditable joint pool without looking at either combat engine."""

from collections import defaultdict
from dataclasses import dataclass
from itertools import combinations
from functools import cached_property
from .fury90_combat import line
from .fury90_import import SLOTS
from .fury90_gems import Choice, candidates, combine
from .fury90_inputs import Placement, inventory, quote
from .fury_combinations import BUDGET


@dataclass(frozen=True)
class Outfit:
    picks: tuple[Placement, ...]
    parts: tuple
    enhancements: Choice | None = None

    @cached_property
    def slots(self):
        cmds = {p.slot: p.command for p in self.picks}
        if len(cmds) != len(self.picks):
            raise ValueError("duplicate replacement")
        if self.enhancements:
            from .fury90_gems import hosts

            for v in self.enhancements.selected:
                cmds.setdefault(v.slot, hosts()[v.slot][1])
                cmds[v.slot] += f",{v.kind}_id={v.id}"
        return cmds

    @cached_property
    def commands(self):
        return tuple(sorted(self.slots.values()))

    @cached_property
    def cost(self):
        return sum(p[-1] for p in self.parts) + (
            self.enhancements.cost if self.enhancements else 0
        )

    def inputs(self, owned):
        if any(p.item is None for p in self.picks):
            return None
        replacements = {p.slot: p.item for p in self.picks}
        if self.enhancements:
            gear = self.enhancements.apply(owned, replacements)
            replacements = {slot: gear[slot] for slot in replacements}
            owned = gear
        return line(owned, replacements)

    def receipt(self, scope):
        snapshot, realm = scope
        return dict(
            snapshot=snapshot,
            realm=realm,
            parts=self.parts,
            cost=sum(p[-1] for p in self.parts),
        )

    def verify(self, root, scope, base, *, catalog=None):
        price, parts = quote(base, self.picks)
        if self.parts != parts or self.cost > BUDGET:
            raise ValueError("receipt mismatch")
        if catalog is not None:
            catalog.verify(self, price)
        elif (
            self.enhancements
            and combine(
                root, scope[0], [self.enhancements], [p.slot for p in self.picks], price
            )
            != self.enhancements
        ):
            raise ValueError("stale enhancements")


def fixed(base, offers):
    """All placements, one affordable high-level pair per slot pair and two full paths."""
    by_slot = defaultdict(list)
    for p in offers:
        by_slot[p.slot].append(p)
        # A unique item can conflict with the other currently equipped ring
        # yet become legal when that ring is replaced in the same purchase.
        receipt = quote(base, [p])
        if receipt:
            yield Outfit((p,), receipt[1])
    for group in by_slot.values():
        group.sort(key=lambda p: (-p.level, p.lots[0], p.key))
    cheap = {
        slot: sorted(group, key=lambda p: (p.lots[0], -p.level, p.key))
        for slot, group in by_slot.items()
    }

    for left, right in combinations(SLOTS, 2):
        # Include the cheapest options so that a high-ilevel prefix cannot
        # consume the entire budget before finding a legal pair.
        choices = []
        for a in by_slot[left][:3] + cheap[left][:2]:
            for b in by_slot[right][:3] + cheap[right][:2]:
                receipt = quote(base, (a, b))
                if receipt:
                    cost, parts = receipt
                    choices.append((-(a.level + b.level), cost, parts, (a, b)))
        if choices:
            _, _, parts, picks = min(choices, key=lambda x: x[:3])
            yield Outfit(picks, parts)

    for path in (cheap, by_slot):
        picks = ()
        for slot in SLOTS:
            for p in path[slot]:
                receipt = quote(base, (*picks, p))
                if receipt:
                    picks = (*picks, p)
                    if len(picks) > 2:
                        yield Outfit(picks, receipt[1])
                    break


# Directions for finding budget-feasible seeds. They never substitute for
# simulating the completed loadout, or depend on a reference DPS measurement.
def directions():
    for strength in (1, 2):
        for first in range(4):
            for second in range(4):
                if first != second:
                    yield (
                        strength,
                        *(
                            1.0 + 0.25 * (i == first) + 0.1 * (i == second)
                            for i in range(4)
                        ),
                    )


def jewelry(root, snapshot):
    from .fury90_bundles import best

    for choice in candidates(root, snapshot):
        yield Outfit((), (), choice)
    for weights in directions():
        choice = best(root, snapshot, weights)
        if choice.parts:
            yield Outfit((), (), choice)


def enhanced(root, snapshot, raw):
    from .fury90_bundles import best

    # Joint gear plus retained-host purchases under the SAME budget.
    by_slot = {}
    for outfit in raw:
        if len(outfit.picks) not in (1, 2):
            continue
        key = outfit.picks[0].slot, len(outfit.picks)
        if key not in by_slot or priority(outfit) < priority(by_slot[key]):
            by_slot[key] = outfit
    for key, outfit in sorted(by_slot.items()):
        changed = [p.slot for p in outfit.picks]
        choice = best(
            root,
            snapshot,
            (2.0, 1.0, 1.1, 1.25, 1.0),
            changes=changed,
            spent=outfit.cost,
        )
        if choice.parts:
            yield Outfit(outfit.picks, outfit.parts, choice)


def priority(outfit):
    return -sum(p.level for p in outfit.picks), outfit.cost, outfit.commands


def pools(root):
    regional = {}
    for scope, base, offers in inventory(root):
        raw = list(fixed(base, offers))
        rows = {}
        if scope[0] not in regional:
            regional[scope[0]] = list(jewelry(root, scope[0]))
        for outfit in (*raw, *regional[scope[0]], *enhanced(root, scope[0], raw)):
            key = outfit.commands
            old = rows.get(key)
            if old is None or (outfit.cost, outfit.parts) < (old.cost, old.parts):
                rows[key] = outfit
        yield scope, base, rows


def verify_levels(outfit, score):
    levels = {"NECK": 295, "FINGER_1": 321, "FINGER_2": 292}
    levels.update({p.slot: p.level for p in outfit.picks})
    expected = {cmd: levels[s] for s, cmd in outfit.slots.items()}
    if score["levels"] != [expected[cmd] for cmd in outfit.commands]:
        raise ValueError("equipped level mismatch")
