"""Reproduce the M70 static audit. No execution of the source under review."""

import csv
from decimal import Decimal as D
import gzip
from hashlib import sha256
import io
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
F = HERE.parents[4] / "standalone/retail-formulas"
sys.path.insert(0, str(F))
from rating_data import attributes

# Audit boundary is fixed even if the project's admission list subsequently grows.
BASELINE = {1, 3, 6, 9, 10, 22, 24, 28}
GROUPS = {
    "reuse": {25, 26, 32},
    "constant": {11, 16, 17},
    "mode": {4},
    "resource": {7},
    "school": {27},
    "target": {20, 21},
    "gear": {18, 19},
    "proc": {5, 15, 29, 31},
    "action": {2, 8, 12, 13, 14, 30},
}
ACTIONS = {
    30: "lights_judgment",
    13: "bag_of_tricks",
    8: "berserking",
    2: "blood_fury",
    12: "fireblood",
    14: "ancestral_call",
}
ON_GCD = "name=on_gcd_racials,value=buff.recklessness.down&buff.recklessness.down&rage<80&buff.sudden_death.down&!cooldown.bladestorm.ready&(!cooldown.execute.ready|!variable.execute_phase)"
SPELLS = {
    5227,
    6562,
    20557,
    20572,
    26297,
    76856,
    92680,
    107072,
    127802,
    154746,
    154748,
    154796,
    154797,
    255647,
    255658,
    255665,
    255669,
    256374,
    256893,
    265221,
    265226,
    273104,
    274738,
    274739,
    274740,
    274741,
    274742,
    291628,
    292360,
    292361,
    292362,
    292363,
    292380,
    292463,
    292473,
    292751,
    292752,
    312411,
    312923,
    365575,
    382767,
    436340,
    436341,
    451918,
    1238623,
    1238677,
}


def require(ok, field):
    if not ok:
        raise ValueError(field)


def table(header, rows):
    buf = io.StringIO()
    out = csv.writer(buf, lineterminator="\n")
    out.writerow(header.split())
    out.writerows(rows)
    return buf.getvalue()


def races(text):
    block = text.split("unsigned util::race_id( race_e race )", 1)[1].split(
        "// race_mask ", 1
    )[0]
    names = {
        int(i): n.lower()
        for n, i in re.findall(r"case RACE_(\w+):\s+return (\d+);", block)
    }
    block = text.split("race_e util::translate_race_id( int rid )", 1)[1].split(
        "return RACE_NONE", 1
    )[0]
    ids = {}
    for i, n in re.findall(r"case\s+(\d+):\s*return RACE_(\w+);", block):
        ids.setdefault(n.lower(), set()).add(int(i))
    require(
        {n: v for n, v in ids.items() if len(v) > 1}
        == {"dark_iron_dwarf": {12, 34}, "maghar_orc": {14, 36}},
        "race aliases",
    )
    sides = {}
    for faction in ("alliance", "horde"):
        block = text.split(f"bool is_{faction}( race_e race )", 1)[1].split(
            "default:", 1
        )[0]
        for name in re.findall(r"case RACE_(\w+):", block):
            require(name.lower() not in sides, "duplicate faction")
            sides[name.lower()] = faction
    require(
        set(names) == set(range(1, 33)) - {23}
        and set(names.values()) == set(ids) == set(sides) | {"pandaren"},
        "race inventory",
    )
    # Later client IDs for the two historical aliases. These are not M70 racial mask IDs.
    client = {n: max(v) for n, v in ids.items()}
    require(len(set(client.values())) == len(names), "client ID collision")
    return names, client, sides


def inventory(text, names):
    rows = re.findall(r'\{\s*(0x\w+),\s*(0x\w+),\s*(\d+),\s*"([^"]+)"', text)
    require(len(rows) == 181 and "12.1.0.69587" in text.splitlines()[0], "M70 table")
    warrior = {i: {} for i in names}
    for mask, cls, sid, name in rows:
        if int(cls, 16) and not int(cls, 16) & 1:
            continue
        for bit in range(64):
            if int(mask, 16) & (1 << bit):
                spells = warrior[bit + 1]
                require(int(sid) not in spells, "duplicate racial")
                spells[int(sid)] = name
    require(
        warrior[24] == warrior[25] == warrior[26] and len(warrior[24]) == 5,
        "pandaren variants",
    )
    actual = sorted(
        (i, names[i], s, t)
        for i, spells in warrior.items()
        if i not in BASELINE
        for s, t in spells.items()
    )
    with (HERE.parent / "racial-coverage/blocked.csv").open() as fp:
        prior = sorted(
            (int(i), n, int(s), t) for i, n, s, t in list(csv.reader(fp))[1:]
        )
    require(len(actual) == 130 and actual == prior, "M70 warrior spells")
    return warrior


def apl(text, warrior):
    rows = [
        r
        for r in csv.DictReader(text.splitlines(), delimiter="\t")
        if r["spec"] == "72"
    ]
    opts = ["if=variable.on_gcd_racials"] * 2 + ["if=buff.recklessness.up"] + ["-"] * 3
    expected = [(35 + j, "default", a, opts[j]) for j, a in enumerate(ACTIONS.values())]
    tokens = {
        re.sub(r"[^a-z_]", "", name.lower().replace(" ", "_"))
        for spells in warrior.values()
        for name in spells.values()
    }
    tokens.update(
        {"tail_swipe", "shadowmeld", "rummage_your_bag", "racial", "use_racial"}
    )
    found = [
        (int(r["line"]), r["list"], r["action"], r["options"])
        for r in rows
        if r["action"] in tokens | set(ACTIONS.values())
    ]
    require(found == expected, "Fury racial actions")
    gates = [r for r in rows if r["options"].startswith("name=on_gcd_racials,")]
    require(
        len(gates) == 1
        and gates[0]["action"] == "variable"
        and gates[0]["line"] == "140"
        and gates[0]["list"] == "variables"
        and gates[0]["options"] == ON_GCD,
        "Fury GCD condition",
    )


def extract(dbc):
    scale = (
        (dbc / "sc_scale_data.inc")
        .read_text()
        .split("// Item\n", 1)[1]
        .split("}", 1)[0]
        .split("{")[1]
    )
    levels = [D(v) for v in re.sub(r"//.*", "", scale).split(",") if v.strip()]
    require(
        len(levels) == 90
        and levels[80] == D("40.52062962")
        and levels[89] == D("131.0804863"),
        "item scaling",
    )
    labels = set()
    spells = {}
    effects = {}
    with (dbc / "sc_spell_data.inc").open() as fp:
        section = None
        for line in fp:
            if line.startswith("static"):
                section = next(
                    (
                        k
                        for k in (
                            "__spell_data[",
                            "__spelleffect_data[",
                            "__spelllabel_data ",
                        )
                        if k in line
                    ),
                    None,
                )
            if section == "__spelllabel_data ":
                if m := re.match(r"^\s*\{\s*(\d+),\s*621\s*\}", line):
                    labels.add(int(m[1]))
            elif section == "__spell_data[":
                m = re.match(r'\s*\{\s*"([^"]+)"\s*,\s*(\d+),', line)
                if m and (sid := int(m[2])) in SPELLS:
                    a = [s.strip() for s in line.split(",")]
                    passive = int(bool(int(line.split("{")[2].split(",")[0]) & 64))
                    spells[sid] = [
                        m[1],
                        passive,
                        *(
                            a[j]
                            for j in (2, 3, 8, 9, 10, 16, 17, 18, 28, 30, 32, 33, 34)
                        ),
                    ]
            elif section == "__spelleffect_data[":
                m = re.match(r"\s*\{\s*(\d+),\s*(\d+),", line)
                if m and (sid := int(m[2])) in SPELLS:
                    a = [s.strip() for s in line.split(",")]
                    key = (sid, 1 + int(a[2]))
                    require(key not in effects, "duplicate effect")
                    # Raw scale products, not final character stats or rounded buff values.
                    raw = (
                        [
                            format(D(a[7]) * levels[i - 1], "f").rstrip("0").rstrip(".")
                            or "0"
                            for i in (81, 90)
                        ]
                        if a[5] == "-1"
                        else ["", ""]
                    )
                    effects[key] = [
                        int(m[1]),
                        *(a[j] for j in (3, 4, 5, 7, 10, 12, 15, 16, 17, 22)),
                        *raw,
                    ]
    require(set(spells) == SPELLS, "spell inventory")
    return spells, effects, labels


def check_reuse(spells, effects, labels, project_ids):
    for sid, number, aura, base, misc in [
        (255658, 1, 471, 1, 0),
        (291628, 1, 471, 1, 0),
        (365575, 1, 318, 1, 0),
        (154796, 1, 290, 1, 0),
        (154797, 1, 193, 1, 0),
        (92680, 1, 193, 1, 0),
        (154746, 1, 132, 5, 1),
        (6562, 1, 29, 0, 0),
    ]:
        row = effects[sid, number]
        require(
            (int(row[1]), int(row[2]), D(row[7]), int(row[8])) == (6, aura, base, misc),
            f"spell {sid}",
        )
    require(effects[291628, 1][1:] == effects[255658, 1][1:], "versatility equivalence")
    require(
        effects[291628, 2][2] == "226"
        and effects[291628, 3][2] == "218"
        and effects[291628, 3][9] == "621",
        "Brush It Off labels",
    )
    require(
        len(labels) == 38
        and len(project_ids) == 5743
        and labels.isdisjoint(project_ids),
        "label 621",
    )
    require(all(spells[sid][1] for sid in (291628, 255658, 365575, 6562)), "passives")
    require(D(effects[76856, 3][5]) == D("1.4"), "Fury mastery")
    require(
        effects[6562, 1][-2:] == ["10.130157405", "32.770121575"]
        and spells[6562][4:7] == ["0"] * 3,
        "Draenei scaling",
    )


def rage_caps(text, effects):
    m = re.search(r'\{\s*1,\s*"Rage",\s*0,\s*(\d+),\s*([\d.]+),', text)
    require(m, "Rage row")
    base, divisor = D(m[1]), D(m[2])
    talent = effects[382767, 1]
    require(talent[2] == "418" and talent[8] == "1", "Overwhelming Rage")
    multiplier = 1 + D(effects[154746, 1][7]) / 100
    return tuple(
        int((base + D(extra)) / divisor * multiplier) for extra in ("0", talent[7])
    )


def accepts(low, high, index):
    word, bit = divmod(index - 1, 64)
    return (low == high == 0) or bool((low, high)[word] & (1 << bit))


def market_masks(names, client, sides):
    root = F.parents[1]
    fixtures = root / "apps/web/tests/auction/completion/fixtures"
    captures = json.loads((root / "standalone/retail-market/captures.json").read_text())
    rows = []
    for snapshot, (_, ch, rh) in sorted(captures.items()):

        def load(kind, digest):
            raw = (fixtures / snapshot / (kind + ".json.gz")).read_bytes()
            require(sha256(raw).hexdigest() == digest, kind)
            data = json.loads(gzip.decompress(raw))
            require(
                data["versions"] == ["12.1.0.69587", "12.1.5.70783"], "market versions"
            )
            return data

        classes = load("classes", ch)["items"]
        req = load("requirements", rh)
        require(
            req["fields"][:3]
            == ["AllowableClass", "AllowableRaces_0", "AllowableRaces_1"]
            and req["fields"][9] == "Flags_1",
            "market schema",
        )
        masks = {}
        count = 0
        for item, (a, b) in req["items"].items():
            old, new = classes[item]
            if not a or a != b or not old or old != new:
                continue
            if old[:2] != [4, 4] or old[2] not in (1, 3, 5, 6, 7, 8, 9, 10, 20):
                continue
            if int(a[0]) and not int(a[0]) & 1:
                continue
            count += 1
            low, high, flags = int(a[1]), int(a[2]), int(a[9]) & 3
            if (low, high) not in ((0, 0), (-1, -1)):
                require(flags in (1, 2), "missing faction oracle")
                masks.setdefault((low, high, flags), []).append(int(item))
        for (lo, hi, flags), items in sorted(masks.items()):
            side = "horde" if flags == 1 else "alliance"
            # Check each signed mask against the independent faction bit.
            allowed = {n for n in sides if sides[n] == side}
            bits = {n for i, n in names.items() if i != 24 and accepts(lo, hi, i)}
            require(bits == allowed, "M70 mask vs faction")
            dropped = sorted(
                i
                for i, n in names.items()
                if n in allowed and not accepts(lo, hi, client[n])
            )
            rows.append(
                (
                    snapshot,
                    count,
                    lo,
                    hi,
                    side,
                    len(items),
                    " ".join(map(str, sorted(items))),
                    " ".join(map(str, dropped)),
                    len(items) * len(dropped),
                )
            )
    return table(
        "snapshot plate_scope low high faction restricted item_ids dropped_m70_if_client dropped_pairs",
        rows,
    )


def report(engine):
    dbc = engine / "dbc/generated"
    names, client, sides = races((engine / "util/util.cpp").read_text())
    baseline = (
        (F / "fury/profile.rs")
        .read_text()
        .split("pub const RACES:", 1)[1]
        .split("];", 1)[0]
    )
    admitted = {int(i): n for n, i in re.findall(r'\("(\w+)", (\d+)\)', baseline)}
    require(admitted == {i: names[i] for i in BASELINE}, "profile baseline")
    warrior = inventory((dbc / "racial_spells.inc").read_text(), names)
    apl((F / "apl.tsv").read_text(), warrior)
    spells, effects, labels = extract(dbc)
    require(
        rage_caps((dbc / "power_type_data.inc").read_text(), effects) == (105, 136),
        "Gnome initial cap",
    )
    with (F / "data/spells.jsonl").open() as fp:
        check_reuse(spells, effects, labels, {json.loads(line)["id"] for line in fp})
    data = [attributes(dbc, level) for level in (81, 90)]
    require(
        data[1] == json.loads((F / "data/ratings.json").read_text())["attributes"],
        "race attributes",
    )
    require(
        all(
            d["races"][24][0] == d["races"][25][0] == d["races"][26][0] == 0
            and d["races"][28][0] == d["races"][32][0] == 1
            for d in data
        ),
        "strength equivalence",
    )
    group = {i: g for g, ids in GROUPS.items() for i in ids}
    require(
        len(group) == sum(map(len, GROUPS.values())) == 23
        and group.keys() == names.keys() - BASELINE,
        "audit coverage",
    )
    rows = []
    for i in sorted(group):
        n = names[i]
        offset = data[0]["races"][i][0]
        require(offset == data[1]["races"][i][0], "race strength")
        rows.append(
            (
                i,
                n,
                client[n],
                *divmod(client[n] - 1, 64),
                sides[n],
                offset,
                *(d["classes"][1][0] + offset for d in data),
                len(warrior[i]),
                " ".join(map(str, sorted(SPELLS & warrior[i].keys()))),
                ACTIONS.get(i, ""),
                group[i],
            )
        )
    require(all(set(warrior[i]) & SPELLS for i in group), "unreviewed race")
    return {
        "masks.csv": market_masks(names, client, sides),
        "races.csv": table(
            "m70 race client client_word client_bit faction str_offset base81 base90 count reviewed_spells action group",
            rows,
        ),
        "spells.csv": table(
            "spell name passive school speed max_scale min_scale scale_ilevel cooldown_ms gcd_ms category_ms duration_ms chance flags icd_ms rppm",
            [(i, *s) for i, s in sorted(spells.items())],
        ),
        "effects.csv": table(
            "spell number effect type aura scale coefficient sp period_ms base misc1 misc2 trigger item81 item90",
            [(i, n, *e) for (i, n), e in sorted(effects.items())],
        ),
    }


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[2] not in ("--write", "--check"):
        raise SystemExit("usage: audit.py ENGINE --write|--check")
    for name, output in report(Path(sys.argv[1])).items():
        if sys.argv[2] == "--write":
            (HERE / name).write_text(output)
        else:
            require((HERE / name).read_bytes() == output.encode(), name)
        print(name, len(output.splitlines()) - 1)
