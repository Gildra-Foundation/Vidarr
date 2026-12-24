"""Generate a normalized level-90 snapshot. No combat samples or tooltip inference."""

from collections import defaultdict
import json
from pathlib import Path
import re
import sys

from units import annotate
from caster_data import cloth
from rating_data import write_ratings
from source import (
    BUILD,
    LEVEL,
    REVISION,
    fetch,
    inventory,
    module_links,
    table,
    tier_sets,
    arcanoweave,
    critical_damage,
    weapon_ratings,
    mid1_trinkets,
    zuljan,
    ulatek,
    mid2_effects,
    voidclaw,
)

NUMBER = r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"


def number(label, line, default=0):
    m = re.search(re.escape(label) + r"(" + NUMBER + ")", line)
    if m:
        return float(m[1])
    if label in line or default is None:
        raise ValueError((label, line))
    return default


def effect(block):
    head, body, *more = block.splitlines()
    m = re.fullmatch(r"(\d+) \(id=(\d+)\) +: (.*)", head)
    title = m[3].split(" | Attributes:")[0]
    kind = int(re.search(r"\((\d+)\)", title)[1])
    aura = (
        re.search(r" \| [^|]+?\((\d+)\)", title) if kind in (6, 35, 65, 174) else None
    )
    row = dict(
        index=int(m[1]),
        id=int(m[2]),
        type=kind,
        aura=int(aura[1]) if aura else 0,
        title=title,
        base=number("Base Value: ", body, None),
        value=number("Scaled Value: ", body, None),
    )
    for label, key in [
        ("AP Coefficient: ", "ap"),
        ("SP Coefficient: ", "sp"),
        ("Trigger Spell: ", "trigger"),
        ("Delay: ", "delay_ms"),
    ]:
        if label in body:
            value = number(label, body)
            if key == "delay_ms" and "_ms" not in body:
                continue
            row[key] = int(value) if key == "trigger" else value
    tick = re.search(r"every (" + NUMBER + r") seconds?", title)
    if tick:
        row["period"] = float(tick[1])
    for key, label in (
        ("resource", "Resource"),
        ("target", "Target"),
        ("misc", "Misc Value"),
        ("misc2", "Misc Value 2"),
    ):
        field = re.search(label + r": ([^|]+)", body)
        if field:
            row[key] = field[1].strip()
    targets = sorted(
        {
            int(a)
            for line in more
            if line.strip().startswith(("Affected Spells:", "Affected Spells (Label):"))
            for a in re.findall(r"\((\d+)\)", line)
        }
    )
    if targets:
        row["targets"] = targets
    return row


def spell(i, block):
    header, *parts = re.split(r"^#(?=\d+ \(id=)", block, flags=re.M)
    meta = defaultdict(list)
    for key, value in re.findall(
        r"^(Duration|Range|Velocity|GCD|Charges|Cooldown|Category Cooldown|Resource|Internal Cooldown|Real PPM|Stacks|Proc Chance|School|Cast Time|Category|Labels) *: (.+)",
        header,
        re.M,
    ):
        meta[key].append(value)
    if "Mastery Affects Points (285)" in header:
        meta["mastery"] = True
    effects = [effect(part) for part in parts]
    if not effects or len(effects) != len({a["index"] for a in effects}):
        raise ValueError(i)
    return dict(id=i, name=block.split(" (id=")[0], meta=meta, effects=effects)


def talents(dbc, specs, traits, spells):
    curves = {}
    for line in (
        (dbc / "item_scaling.inc")
        .read_text()
        .split("__curve_point_data")[1]
        .split("} };")[0]
        .splitlines()
    ):
        if line.startswith("  {"):
            c, _, rank, v, *_ = line.strip(" {},").replace("f", "").split(",")
            curves[int(c), float(rank)] = float(v)
    points = defaultdict(list)
    for d, index, op, c in table(dbc, "trait_data", 1):
        points[d, index + 1].append((op, c))
    choices = defaultdict(set)
    for t in traits:
        if t[0] == 4:
            choices[t[1], t[16]].update(set(t[14]) - {0})
    for t in traits:
        tree, cls, entry, node, ranks, _, definition, sid, replace, override = t[:10]
        active = {i for i, (owner, _) in specs.items() if not cls or owner == cls}
        if tree != 3 and any(t[14]):
            active.intersection_update(t[14])
        if tree == 3:
            # trait_data_t::is_hero_trait_available uses the selector (e.g. Chronowarden).
            active.intersection_update(choices[cls, t[16]])
        if not active:
            raise ValueError(("unreachable", entry))
        row = dict(
            entry=entry,
            tree=tree,
            node=node,
            ranks=ranks,
            definition=definition,
            spell=sid,
            replace=replace,
            override=override,
            name=t[13],
            hero=t[16],
            kind=t[17],
            specs=sorted(active),
            declared_specs=sorted(set(t[14]) - {0}),
            granted=sorted(set(t[15]) - {0}),
        )
        if sid:
            row["curves"] = {}
            for e in spells[sid]["effects"]:
                idx = e["index"]
                ops = points.get((definition, idx), [])
                if not ops:
                    continue
                values = []
                for rank in range(1, ranks + 1):
                    candidates = set()
                    for op, c in ops:
                        if op not in (0, 1):
                            raise ValueError(op)
                        if (c, rank) in curves:
                            candidates.add(curves[c, rank] * (e["base"] if op else 1))
                    if not candidates:
                        candidates.add(
                            e["base"]
                        )  # player.cpp skips absent curve points
                    if len(candidates) != 1 or e["value"] != e["base"]:
                        raise ValueError((entry, idx, candidates, e))
                    values.append(candidates.pop())
                row["curves"][idx] = dict(operations=ops, values=values)
        yield row


def generate(dbc, raw):
    specs, traits, books = inventory(dbc)
    spells = {k: spell(k, raw[k]) for k in sorted(raw)}
    rows = list(talents(dbc, specs, traits, spells))
    annotate(dbc, specs, rows, spells)
    heroes = {k: n for k, n, _ in table(dbc, "trait_data", 3)}
    book = [
        dict(
            source=source,
            cls=cls,
            spec=spec,
            spell=i,
            replace=replace,
            name=name or spells[i]["name"],
        )
        for source, cls, spec, i, replace, name in books
    ]
    links = module_links(dbc)
    needed = (
        {s for t in traits for s in t[7:10]}
        | {i for b in books for i in b[3:5]}
        | {i for ids in links.values() for i in ids}
        | {
            e["trigger"]
            for s in spells.values()
            for e in s["effects"]
            if "trigger" in e
        }
    )
    info = dict(
        build=BUILD,
        revision=REVISION,
        level=LEVEL,
        specs=specs,
        heroes=heroes,
        divisors={r[1].lower(): r[4] for r in table(dbc, "power_type_data") if r[1]},
        modules=links,
        tier_sets=tier_sets(dbc),
        missing=sorted(needed - spells.keys() - {0}),
    )
    return info, rows, book, list(spells.values())


def write(data, output):
    output.mkdir(exist_ok=True)
    for name, rows in zip(("manifest", "talents", "book", "spells"), data, strict=True):
        if name == "manifest":
            (output / "manifest.json").write_text(
                json.dumps(rows, ensure_ascii=False, indent=2) + "\n"
            )
        else:
            (output / (name + ".jsonl")).write_text(
                "".join(
                    json.dumps(
                        r, ensure_ascii=False, separators=(",", ":"), allow_nan=False
                    )
                    + "\n"
                    for r in rows
                )
            )


if __name__ == "__main__":
    sim, root = sys.argv[1:]
    dbc = Path(root) / "engine/dbc/generated"
    write(generate(dbc, fetch(sim, dbc)), Path("data"))
    write_ratings(dbc, Path("data"))
    Path("data/cloth.json").write_text(json.dumps(cloth(sim), indent=2) + "\n")
    Path("data/voidclaw.json").write_text(json.dumps(voidclaw(sim), indent=2) + "\n")
    Path("data/arcanoweave.json").write_text(
        json.dumps(arcanoweave(sim), indent=2) + "\n"
    )
    Path("data/critical_damage.json").write_text(
        json.dumps(critical_damage(sim, dbc), indent=2) + "\n"
    )
    Path("data/mid2_effects.json").write_text(
        json.dumps(mid2_effects(sim, dbc), indent=2) + "\n"
    )
    Path("data/ulatek.json").write_text(json.dumps(ulatek(sim), indent=2) + "\n")
    Path("data/zuljan.json").write_text(json.dumps(zuljan(sim), indent=2) + "\n")
    Path("data/mid1_trinkets.json").write_text(
        json.dumps(mid1_trinkets(sim), indent=2) + "\n"
    )
    Path("data/weapon_ratings.json").write_text(
        json.dumps(weapon_ratings(sim, dbc), indent=2) + "\n"
    )
