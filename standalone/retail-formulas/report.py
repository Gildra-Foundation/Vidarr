"""Generate searchable tables for review, using the same operation mapping as Rust."""

import csv
from collections import Counter
from compile import catalog, classify, divisor, passive_scale


def formula(s, e, v, m):
    op = classify(s, e)
    if op in ("Trigger", "ProcLink"):
        expr = str(e["trigger"])
    elif op == "Unresolved":
        expr = f"raw({v})"
    elif op == "Mastery":
        expr = f"{e['sp']}*MasteryPoints/100"
    elif op in ("Damage", "Heal", "DamageTick", "HealTick", "Absorb"):
        expr = f"{v}" + "".join(
            f"{e[k]:+}*{k.upper()}" for k in ("ap", "sp") if e.get(k)
        )
    elif op == "Resource":
        expr = f"{v}/{divisor(m,e):g} {e['resource']}"
    elif op == "Flat":
        expr = str(v)
    elif op == "Multiplier":
        v *= passive_scale(s, e)
        expr = f"1+({v})/100"
    elif op == "Seconds":
        expr = f"{v}/1000"
    elif op in (
        "HealthFraction",
        "WeaponFraction",
        "ResourceFraction",
        "CritChance",
        "Leech",
        "Fraction",
    ):
        expr = f"{v}/100"
    else:
        raise ValueError(op)
    return f"#{e['index']} {op}({expr})"


def status(s):
    ops = {classify(s, e) for e in s["effects"]}
    if ops - {"Unresolved", "Trigger", "ProcLink"}:
        return "mixed" if ops & {"Unresolved", "Trigger", "ProcLink"} else "numeric"
    return "links" if ops - {"Unresolved"} else "raw"


def expressions(m, s, t=None, r=None):
    curves = t["curves"] if t else {}

    def value(e):
        c = curves.get(str(e["index"]))
        return c["values"][r - 1] if c else e["value"]

    return " | ".join(formula(s, e, value(e), m) for e in s["effects"])


def report():
    m, spells, traits, book = catalog()
    talents = [t for t in traits if t["spell"] and t["tree"] != 6]
    with open("talents.tsv", "w") as f:
        out = csv.writer(f, delimiter="\t", lineterminator="\n")
        out.writerow(
            ["Entry", "Spell", "Name", "Tree", "Specs", "Rank", "Status", "Effects"]
        )
        for t in talents:
            s = spells[t["spell"]]
            tree = (
                m["heroes"][str(t["hero"])]
                if t["hero"]
                else {1: "class", 2: "spec"}[t["tree"]]
            )
            for rank in range(1, t["ranks"] + 1):
                out.writerow(
                    [
                        t["entry"],
                        s["id"],
                        t["name"],
                        tree,
                        ",".join(map(str, t["specs"])),
                        rank,
                        status(s),
                        expressions(m, s, t, rank),
                    ]
                )
    with open("spells.tsv", "w") as f:
        out = csv.writer(f, delimiter="\t", lineterminator="\n")
        out.writerow(["Spell", "Name", "Status", "Effects"])
        for s in spells.values():
            out.writerow([s["id"], s["name"], status(s), expressions(m, s)])

    def totals(rows):
        counts = Counter(status(spells[t["spell"]]) for t in rows)
        return [
            len(rows),
            sum(t["ranks"] for t in rows),
            *(counts[k] for k in ("numeric", "mixed", "links", "raw")),
        ]

    with open("coverage.tsv", "w") as f:
        out = csv.writer(f, delimiter="\t", lineterminator="\n")
        out.writerow(
            ["ID", "Spec", "Entries", "Ranks", "Numeric", "Mixed", "Links", "Raw"]
        )
        for i, (_, name) in m["specs"].items():
            out.writerow(
                [i, name, *totals([t for t in talents if int(i) in t["specs"]])]
            )
        out.writerow(["-", "UNIQUE", *totals(talents)])
    print(Counter(classify(s, e) for s in spells.values() for e in s["effects"]))


if __name__ == "__main__":
    report()
