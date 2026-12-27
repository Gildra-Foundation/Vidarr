"""M82. Quote verified static enhancements for retained Slayer jewelry.

Run retail_search.fury90_gems_probe first. Combine before reserving money or
adding stats. Quoting each host separately would reuse the first price tier.
"""

from collections import Counter
from dataclasses import dataclass, replace
from functools import lru_cache
from hashlib import sha256
import json

from .fury90_import import SLOTS, archive, options
from .fury_combinations import BUDGET

HOSTS = ("NECK", "FINGER_1", "FINGER_2")
CATALOG = "44c069d9fc0856a7bc1a54270077c9982b2253dfbc6a9cccbd8f066b5473c1fc"


@lru_cache(maxsize=1)
def hosts():
    _, items, _ = archive()
    return {
        s: (
            items[SLOTS[s]]["item"]["id"],
            SLOTS[s] + "=" + options(SLOTS[s], items[SLOTS[s]]),
        )
        for s in HOSTS
    }


@dataclass(frozen=True)
class Offer:
    slot: str
    kind: str
    id: int
    item: int
    ratings: tuple
    strength: int
    category: int
    units: tuple

    @property
    def key(self):
        return (self.slot, self.kind, self.id, self.item)


def offers(region):
    labels = {SLOTS[s]: s for s in HOSTS}
    for r in region["entries"]:
        for host in r["slots"]:
            yield Offer(
                labels[host],
                r["kind"],
                r["id"],
                r["item"],
                tuple(r["ratings"]),
                r["strength"],
                r["category"],
                tuple(r["units"]),
            )


@lru_cache(maxsize=4)
def pool(root, snapshot):
    raw = (root / "m82/gems/verified.json").read_bytes()
    if sha256(raw).hexdigest() != CATALOG:
        raise ValueError("unexpected enhancement prices or equipment")
    (region,) = [r for r in json.loads(raw)["regions"] if r["snapshot"] == snapshot]
    if region["budget"] != BUDGET:
        raise ValueError("different equipment budget")
    return {r.key: r for r in offers(region)}


@dataclass(frozen=True)
class Choice:
    selected: tuple
    cost: int

    @property
    def parts(self):
        return tuple(v.key for v in self.selected)

    @property
    def commands(self):
        commands = {}
        for v in self.selected:
            commands.setdefault(v.slot, hosts()[v.slot][1])
            commands[v.slot] += f",{v.kind}_id={v.id}"
        return tuple(commands.values())

    @property
    def ratings(self):
        return tuple(sum(v.ratings[i] for v in self.selected) for i in range(4))

    @property
    def strength(self):
        return sum(v.strength for v in self.selected)

    def apply(self, owned, replacements=None):
        replacements = replacements or {}
        result = owned | replacements
        for v in self.selected:
            item = result[v.slot]
            if v.slot not in replacements and item.ident != hosts()[v.slot][0]:
                raise ValueError("changed enhancement host")
            result[v.slot] = replace(
                item,
                strength=item.strength + v.strength,
                ratings=tuple(
                    a + b for a, b in zip(item.ratings, v.ratings, strict=True)
                ),
            )
        return result


def quote(selected, changes=(), spent=0):
    if type(spent) is not int or not 0 <= spent <= BUDGET:
        raise ValueError("invalid equipment cost")
    blocked = set(changes)
    if not blocked <= SLOTS.keys():
        raise ValueError("unknown replacement slot")
    ordered = tuple(
        sorted(selected, key=lambda x: (HOSTS.index(x.slot), x.kind != "gem"))
    )
    occupied, categories, goods = set(), set(), {}
    for v in ordered:
        key = (v.slot, v.kind)
        if v.slot in blocked or key in occupied:
            raise ValueError("replaced or duplicate enhancement slot")
        occupied.add(key)
        if v.category:
            if v.category != 698 or v.category in categories:
                raise ValueError("gem category limit")
            categories.add(v.category)
        goods[v.item] = v
    total = 0
    for item, n in Counter(v.item for v in ordered).items():
        price = goods[item].units[n - 1]
        if price is None:
            raise ValueError("insufficient commodity stock")
        total += price
    if spent + total > BUDGET:
        raise ValueError("insufficient remaining budget")
    return Choice(ordered, total)


def combine(root, snapshot, choices, changes=(), spent=0):
    available = pool(root, snapshot)
    try:
        selected = [available[key] for c in choices for key in c.parts]
    except KeyError as e:
        raise ValueError("unavailable enhancement") from e
    return quote(selected, changes, spent)


def candidates(root, snapshot, changes=(), spent=0, *, paired=False):
    """Single-host choices. Optionally pair each supported ring gem and enchant."""
    excluded = set(changes)
    quote((), excluded, spent)
    available = pool(root, snapshot)
    for v in available.values():
        if v.slot in excluded or spent + v.units[0] > BUDGET:
            continue
        yield Choice((v,), v.units[0])
        if paired and v.kind == "enchant":
            for gem in available.values():
                if (
                    gem.slot == v.slot
                    and gem.kind == "gem"
                    and spent + v.units[0] + gem.units[0] <= BUDGET
                ):
                    yield quote((gem, v), excluded, spent)
