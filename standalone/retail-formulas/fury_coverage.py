"""Rebuild the Fury inventory from the checked-in Live snapshot.

Run `python3 fury_coverage.py` and `python3 -m unittest test_fury_coverage`.
One talent row is one (entry, rank), including alternative choices. APL rows
group equal commands, counting source lines, never casts. Static expressions
use report.py's operation vocabulary. They do not prove an effect is modeled.
The companion test exercises every rank against the compiled two_strikes API.
"""

import argparse
from collections import defaultdict
import csv
import io
from pathlib import Path
import re

from compile import catalog
from report import expressions, status

ROOT = Path(__file__).resolve().parent
DOCS = ROOT.parents[1] / "docs/gildra-engine"
FURY = 72
KINDS = {0: "single", 1: "tiered", 2: "choice", 3: "selector"}

# Effect scope within Fury::two_strikes only. This list is checked against
# the public Rust method, not inferred from spell names or static operations.
CONTROL = {
    112224: "Скорость атак и глобальный кулдаун",
    112233: "Сила от брони",
    112235: "Броня для Armored to the Teeth",
    112248: "Шанс критического удара",
    112255: "Урон Raging Blow и возврат заряда под Enrage",
    112259: "Запас и возврат зарядов Raging Blow",
    112266: "Множитель прямого урона обеих атак",
    112268: "Шанс Enrage от Bloodthirst без первого удара по цели",
    112292: "Крит Bloodthirst и продление Enrage с учётом крита",
    112296: "Шанс и дополнительный урон крита Raging Blow",
    112299: "Урон обеих атак под Enrage",
}
# Independent of their talent entries. The fixed control neither evaluates
# the APL conditions nor requires selecting the two ability nodes.
STRIKES = {
    "bloodthirst": "Урон до брони раз в три глобальных кулдауна и шанс Enrage",
    "raging_blow": "Урон обеих рук до брони и баланс зарядов",
}

# The class spellbook contains both the generic and replacement spells.
# Resolve the Fury replacements. Thunder Blast 435607 is the talent, not
# the action. Attack 88163 is the spellbook marker for native auto attacks.
WARRIOR = {
    "auto_attack": 88163,
    "charge": 100,
    "pummel": 6552,
    "execute": 5308,
    "whirlwind": 190411,
    "bloodbath": 335096,
    "crushing_blow": 335097,
    "thunder_blast": 435222,
}
# Live 18428cd, racial_spells.inc, mask including warrior. These identities
# are not spell effect records in the local catalog.
RACIALS = {
    "lights_judgment": (255647, "Light's Judgment"),
    "bag_of_tricks": (312411, "Bag of Tricks"),
    "berserking": (26297, "Berserking"),
    "blood_fury": (20572, "Blood Fury"),
    "fireblood": (265221, "Fireblood"),
    "ancestral_call": (274738, "Ancestral Call"),
}
DIRECTIVES = {
    "snapshot_stats": ("control", "Снимок характеристик"),
    "variable": ("control", "Переменная"),
    "run_action_list": ("control", "Переход к списку"),
    "call_action_list": ("control", "Вызов списка"),
    "potion": ("consumable", "Зелье"),
    "use_item": ("item", "Применение предмета"),
}


def token(name):
    return name.lower().replace("'", "").replace(" ", "_").replace(",", "")


def apl():
    groups = defaultdict(list)
    conditions = defaultdict(list)
    with (ROOT / "apl.tsv").open(encoding="utf-8") as stream:
        for line in csv.DictReader(stream, delimiter="\t"):
            if int(line["spec"]) != FURY:
                continue
            groups[line["action"]].append(line)
            for key in sorted(set(re.findall(r"\btalent\.(\w+)", line["options"]))):
                conditions[key].append(line["line"])
    return groups, conditions


def action_rows(groups, spells, talents):
    for action, lines in groups.items():
        category, spell = "warrior", None
        if action in DIRECTIVES:
            category, name = DIRECTIVES[action]
        elif action in RACIALS:
            category = "racial"
            spell, name = RACIALS[action]
        else:
            if action == "invoke_external_buff":
                if not all("name=power_infusion" in r["options"] for r in lines):
                    raise ValueError("Check external buff identity")
                category, spell = "external", 10060
            elif action in WARRIOR:
                spell = WARRIOR[action]
            else:
                # Reject ambiguity, e.g. a second talent with the same name.
                (spell,) = [t["spell"] for t in talents if token(t["name"]) == action]
            name = spells[spell]["name"]
            if (
                category == "warrior"
                and action != "auto_attack"
                and token(name) != action
            ):
                raise ValueError(f"Different spell for {action}")
        yield dict(
            action=action,
            name=name,
            category=category,
            spell=spell,
            static_status=status(spells[spell]) if spell in spells else "",
            lines=len(lines),
            apl_sources=" ".join(f"{r['list']}@{r['line']}" for r in lines),
            two_strikes=STRIKES.get(action, ""),
            apl_priority_evaluated="no",
        )


def tables():
    manifest, spells, traits, _ = catalog()
    if manifest["build"] != "12.1.0.69587" or manifest["specs"]["72"] != [
        1,
        "WARRIOR_FURY",
    ]:
        raise ValueError("Check spell bindings for the new build")
    groups, conditions = apl()
    talents = [t for t in traits if FURY in t["specs"]]
    if unknown := set(conditions) - {token(t["name"]) for t in talents}:
        raise ValueError(f"Unknown APL talent references {unknown}")
    main, extra = [], []
    for t in sorted(talents, key=lambda x: (x["tree"], x["hero"], x["node"])):
        tree, entry, spell = t["tree"], t["entry"], t["spell"]
        hero = manifest["heroes"].get(str(t["hero"]))
        group = {1: "Warrior", 2: "Fury", 3: hero, 4: "Hero selector", 6: "Omnium"}[
            tree
        ]
        name = hero if tree == 4 else t["name"]
        if not group or not name or (tree == 4) != (spell == 0):
            raise ValueError(f"Invalid talent metadata for {entry}")
        rows = main if tree in (1, 2, 3) else extra
        for rank in range(1, t["ranks"] + 1):
            rows.append(
                dict(
                    tree=group,
                    hero=t["hero"] or None,
                    node=t["node"],
                    kind=KINDS[t["kind"]],
                    entry=entry,
                    rank=rank,
                    max_rank=t["ranks"],
                    granted_in_tree=FURY in t["granted"],
                    name=name,
                    spell=spell or None,
                    static_status=status(spells[spell]) if spell else "",
                    static_terms=(
                        expressions(manifest, spells[spell], t, rank) if spell else ""
                    ),
                    apl_talent_lines=" ".join(conditions.get(token(name), ())),
                    two_strikes_accepts=entry in CONTROL,
                    two_strikes_scope=CONTROL.get(entry, ""),
                    dps_evidence=(
                        "изменение в контроле двух атак"
                        if entry in CONTROL
                        else "не проверено"
                    ),
                )
            )
    return {
        "fury-coverage.csv": main,
        "fury-coverage-extra.csv": extra,
        "fury-coverage-apl.csv": list(action_rows(groups, spells, talents)),
    }


def render(rows):
    stream = io.StringIO()
    out = csv.DictWriter(stream, fieldnames=rows[0], lineterminator="\n")
    out.writeheader()
    out.writerows(rows)
    return stream.getvalue().encode("utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Compare without writing")
    args = parser.parse_args()
    for filename, rows in tables().items():
        path = DOCS / filename
        if args.check:
            if path.read_bytes() != render(rows):
                raise SystemExit(f"Out of date: {path}")
        else:
            path.write_bytes(render(rows))
        print(filename, len(rows))
