"""Generate Fury formulas from Vidarr SimC 18428cd (live, not PTR)."""

from pathlib import Path
import ast, sys, re, json, subprocess, collections

sim, root = sys.argv[1:3]
dbc = Path(root) / "engine/dbc/generated"


def table(file, index=0):
    text = (dbc / (file + ".inc")).read_text().split("static ")[index + 1]
    for line in text.splitlines()[1:]:
        if line.startswith("  { "):
            yield ast.literal_eval(
                line.strip().rstrip(",").replace("{", "[").replace("}", "]")
            )


groups = {1: "Warrior", 2: "Fury", 60: "Slayer", 61: "Mountain Thane", 6: "Omnium"}
entries = []
for t in table("trait_data"):
    if not ((t[1] == 1 and t[0] in (1, 2, 3)) or (t[1] == 0 and t[0] == 6)):
        continue
    if any(t[14]) and 72 not in t[14]:
        continue
    group = groups[t[16] if t[0] == 3 else t[0]]
    entries.append(
        dict(
            group=group,
            entry=t[2],
            node=t[3],
            ranks=t[4],
            definition=t[6],
            spell=t[7],
            replace=t[8],
            override=t[9],
            name=t[13],
            kind=t[17],
        )
    )
spells = {}
for file in ("class_spells", "specialization_spells", "rank_spells"):
    for c, s, i, replace, name, *_ in table(file):
        if c == 1 and s in (0, 72):
            spells[i] = dict(
                group="Spellbook", spell=i, name=name, replace=replace, ranks=1
            )
entries += spells.values()
# Explicitly referenced by sc_warrior.cpp rather than ordinary trigger links.
extra = [
    137047,
    132404,
    126664,
    184362,
    335096,
    335097,
    85739,
    1299944,
    262115,
    52437,
    445579,
    445836,
    446005,
    435791,
    445584,
    445606,
    446918,
    458689,
    456120,
    1270731,
    435615,
    437152,
    437121,
    446035,
    1269349,
    1265560,
    376080,
    435222,
    113344,
    117313,
    1265356,
    383978,
    385042,
    388539,
    1299405,
    447513,
]
points = {(d, j + 1): (op, curve) for d, j, op, curve in table("trait_data", 1)}
wanted = {
    curve
    for (d, j), (op, curve) in points.items()
    if d in {e.get("definition") for e in entries}
}
curves = {}
for line in (
    (dbc / "item_scaling.inc")
    .read_text()
    .split("__curve_point_data")[1]
    .split("} };")[0]
    .splitlines()
):
    if not line.startswith("  {"):
        continue
    fields = line.strip(" {},").replace("f", "").split(",")
    if int(fields[0]) in wanted:
        curves[int(fields[0]), float(fields[2])] = float(fields[3])


def query(ids):
    sp = {}
    ids = sorted(set(ids) - {0})
    for start in range(0, len(ids), 70):
        q = subprocess.check_output(
            [
                sim,
                "spell_query="
                + "|".join("spell.id=" + str(i) for i in ids[start : start + 70])
                + "@81",
            ],
            text=True,
        )
        if "18428cd" not in q or "12.1.0.69587 Live" not in q:
            raise ValueError("Expected SimC 18428cd / 12.1.0.69587 Live")
        for x in q.split("Name             : ")[1:]:
            sp[int(re.search(r"id=(\d+)", x)[1])] = x
    if set(ids) != set(sp):
        raise ValueError(set(ids) - set(sp))
    return sp


extra += [
    458386,
    1271980,
    1271985,
    460670,
    52174,
    118779,
    105771,
    32216,
    202166,
    97463,
    202147,
    458245,
    132169,
    132168,
    202164,
    147833,
    383116,
    435203,
    446044,
    438598,
    1265600,
    1265598,
    1289063,
    1287772,
    1287774,
    1287771,
    1287770,
    1286716,
    1286721,
    1286970,
    1263002,
    1287908,
    1287955,
    1287665,
    1287663,
    386045,
]
pending = {i for e in entries for i in (e["spell"], e.get("override", 0)) if i} | set(
    extra
)
raw = {}
while pending:
    raw.update(query(pending))
    pending = {
        int(i) for x in raw.values() for i in re.findall(r"Trigger Spell: (\d+)", x)
    } - raw.keys()


def effects(x):
    return re.findall(
        r"^#(\d+) \(id=(\d+)\) +: ([^\n]*)\n +Base Value: ([^\n]+)", x, re.M
    )


def number(pattern, text, default=0.0):
    m = re.search(pattern + r"(-?[\d.]+)", text, re.M)
    return float(m[1]) if m else default


by_id = {e["spell"]: e for e in entries}
assert len(by_id) == len(entries)
catalog = []
for i, x in sorted(raw.items()):
    row = by_id.get(i, dict(spell=i, name=x.split(" (id=")[0], group="Linked", ranks=1))
    row["meta"] = dict(
        re.findall(
            r"^(Duration|Range|GCD|Charges|Cooldown|Category Cooldown|Resource|Internal Cooldown|Real PPM|Stacks|Proc Chance|School|Cast Time) *: (.+)",
            x,
            re.M,
        )
    )
    row["category"] = int(number("^Category +: ", x))
    row["effects"] = []
    blocks = re.split(r"^#\d+ \(id=", x, flags=re.M)[1:]
    if len(blocks) != len(effects(x)) or not blocks:
        raise ValueError(i)
    for (j, key, header, body), block in zip(effects(x), blocks):
        j = int(j)
        base = number("Scaled Value: ", body, None)
        if base is None:
            raise ValueError((i, body))
        values = []
        for rank in range(1, row["ranks"] + 1):
            v = base
            if (row.get("definition"), j) in points:
                op, c = points[row["definition"], j]
                if op not in (0, 1):
                    raise ValueError(op)
                v = curves[c, rank] * (base if op else 1)
            values.append(v)
        targets = re.search(r"Affected Spells: (.+)", block)
        row["effects"].append(
            dict(
                index=j,
                id=int(key),
                kind=header.split(" | Attributes:")[0],
                values=values,
                ap=number("AP Coefficient: ", body),
                sp=number("SP Coefficient: ", body),
                trigger=int(number("Trigger Spell: ", body)),
                tick=number("every ", header),
                detail=body,
                targets=(
                    sorted(
                        {
                            int(a)
                            for a in re.findall(r"\((\d+)\)", targets[1])
                            if int(a) in raw
                        }
                    )
                    if targets
                    else []
                ),
            )
        )
    catalog.append(row)
print(
    collections.Counter(e["group"] for e in catalog),
    sum(len(e["effects"]) for e in catalog),
)
Path(__file__).with_name("data.jsonl").write_text(
    "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in catalog)
)
