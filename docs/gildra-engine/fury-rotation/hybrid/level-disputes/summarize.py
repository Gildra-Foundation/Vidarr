"""Reconcile disputed physical keys with prices and independent static evidence."""

from collections import Counter, defaultdict
import csv
import gzip
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ENGINE = HERE.parents[2]
ROOT = ENGINE.parents[1]
sys.path.insert(0, str(ROOT))
from standalone.retail_search.fury_levels_m92 import curve, operations

LIMIT = 12_500_000
WEARERS = dict(elf="BloodElf81", panda="Pandaren90", dwarf="Dwarf90")
PAIR = {"head", "chest"}
FILES = dict(base="levels.json.gz", extra="owned-levels.json.gz")


def source(file):
    return json.loads(file.read_bytes())


def rows(path):
    with path.open() as stream:
        return list(csv.DictReader(stream))


def write(path, fields, records):
    with path.open("w") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(fields.split())
        writer.writerows(records)


def identity(r):
    item, context, bonuses, mods = r[:4]
    return item, context, tuple(bonuses), tuple(map(tuple, mods))


def references():
    fixtures = ROOT / "apps/web/tests/auction/completion/fixtures"
    for snapshot in source(Path("captures.json")):
        for path in sorted((fixtures / snapshot).glob("**/*references.json")):
            if path.name == "class-references.json":
                continue
            for record in source(path):
                x = record["offer"]
                yield identity(
                    [
                        x["itemId"],
                        x["contextId"],
                        x["bonusIds"],
                        [(m["type"], m["value"]) for m in x["modifiers"]],
                    ]
                )


def count(records):
    return len({int(r["key"]) for r in records})


def equal_after_removing_cap(r):
    return int(r["addon"]) > 0 and r["without_cap"] == r["addon"]


def reconcile(records, tables):
    seen = set()
    signatures = {}
    vetoes = Counter()
    grouped = defaultdict(list)
    for r in records:
        lot = r["capture"], r["realm"], r["lot"]
        assert lot not in seen
        seen.add(lot)
        table, i = r["table"], int(r["key"])
        assert 0 <= i < len(tables[table])
        actual = int(r["addon"])
        assert actual == (tables[table][i][-1] or 0) and actual != int(r["dbc"])
        levels = r["dbc"], r["addon"], r["without_cap"]
        assert signatures.setdefault((table, i), levels) == levels
        price = int(r["copper"])
        assert price > 0 and (table == "base" or price > LIMIT)
        bucket = "high" if price > LIMIT else "within"
        grouped[table, bucket].append(r)
        if price > LIMIT:
            for wearer, profile in WEARERS.items():
                if r[wearer] not in {"ineligible", "before_level_check"}:
                    vetoes[(*lot[:2], profile)] += 1
    assert vetoes == Counter(
        {
            (r["snapshot"], r["realm"], r["wearer"]): int(r["count"])
            for r in rows(HERE.parent / "owned-price/reasons.csv")
            if r["reason"] == "level_disagreement"
        }
    )
    assert len(records) == 58_615
    assert Counter(t for t, _ in signatures) == {"base": 11681, "extra": 17983}
    assert count(grouped["base", "within"]) == 11681
    return grouped


def summary(grouped):
    for (table, bucket), items in sorted(grouped.items()):
        for wearer, profile in WEARERS.items():
            pair = [r for r in items if r[wearer] in PAIR]
            cap = [r for r in pair if equal_after_removing_cap(r)]
            tally = Counter(r[wearer] for r in items)
            assert tally.keys() <= {
                "head",
                "chest",
                "ineligible",
                "before_level_check",
                "effect_or_limit",
                "other_stats",
                "other_slot",
                "weapon_or_stack",
                "conversion",
            }
            yield [
                table,
                bucket,
                profile,
                len(items),
                count(items),
                count(r for r in items if equal_after_removing_cap(r)),
                *(
                    tally[k]
                    for k in (
                        "ineligible",
                        "before_level_check",
                        "conversion",
                        "effect_or_limit",
                        "other_stats",
                        "weapon_or_stack",
                        "other_slot",
                        "head",
                        "chest",
                    )
                ),
                count(pair),
                len(cap),
                count(cap),
            ]


def check_rules(db, entry, r):
    # Both absolute predictions are independent of the Rust curve evaluator.
    groups = operations(entry[2], db)
    if 51 not in groups:
        assert groups.keys() in ({49}, {49, 52})
        assert groups[49][-1][1]["fixed"]["squishEra"] == 0
        assert not equal_after_removing_cap(r)
        return (
            "fixed+craft" if 52 in groups else "fixed",
            "",
            "",
            "",
            groups[49][-1][0],
        )
    assert groups.keys() == {51}
    assert [m[0] for m in entry[3]] == [9, 28]
    drop, tuning = [m[1] for m in entry[3]]
    cap = db["tuning"][str(tuning)]
    bonus, cfg, _ = groups[51][-1]
    rule = cfg["drop"]
    assert rule == min(groups[51], key=lambda x: x[1]["drop"]["priority"])[1]["drop"]
    assert 0 < cap < drop
    points = db["curves"][str(rule["curveId"])]
    assert curve(points, cap) + rule["offset"] == int(r["dbc"])
    assert curve(points, drop) + rule["offset"] == int(r["addon"])
    assert equal_after_removing_cap(r)
    return "cap", drop, tuning, cap, bonus


def extra_groups(high, extra, static):
    # Audited independently from the affordable probes. Missing M92 entries
    # are explicit and cannot change the purchase or equipment decision.
    counts = defaultdict(Counter)
    examples = {}
    for r in high:
        i = int(r["key"])
        examples[i] = r
        counts[i]["rows"] += 1
        for w in WEARERS:
            counts[i][w] += int(r[w] in PAIR)
    groups = defaultdict(Counter)
    for i, r in examples.items():
        equal = equal_after_removing_cap(r)
        entry = extra[i]
        try:
            if equal:
                assert len({check_rules(db, entry, r) for db in static.values()}) == 1
                family = "51_reproduced"
            else:
                kinds = {
                    tuple(sorted(operations(entry[2], db))) for db in static.values()
                }
                assert len(kinds) == 1
                family = "+".join(map(str, kinds.pop()))
        except KeyError:
            family = "missing_static_entry"
        tally = groups[(int(equal), family)]
        tally.update(counts[i])
        tally["keys"] += 1
    for (equal, family), tally in sorted(groups.items()):
        yield [
            equal,
            family,
            tally["keys"],
            tally["rows"],
            *(tally[w] for w in WEARERS),
        ]


def probes(affordable, base, static, exact):
    found = defaultdict(list)
    for r in affordable:
        if any(r[w] in PAIR for w in WEARERS):
            assert r["elf"] == r["panda"] == r["dwarf"]
            found[int(r["key"])].append(r)
    assert len(found) == 328
    previews = source(ENGINE / "fury-levels-m92-previews.json")
    for i, offers in sorted(found.items(), key=lambda x: (-len(x[1]), x[0])):
        entry = base[i]
        assert identity(entry) not in exact
        r = min(offers, key=lambda x: int(x["copper"]))
        checks = {check_rules(db, entry, r) for db in static.values()}
        assert len(checks) == 1
        item = entry[0]
        yield [
            i,
            item,
            r["elf"],
            len(offers),
            r["capture"],
            r["realm"],
            r["lot"],
            r["copper"],
            r["dbc"],
            r["addon"],
            *checks.pop(),
            int(str(item) in previews),
        ]


def inputs():
    with gzip.open(HERE / "lots.csv.gz", "rt") as stream:
        records = list(csv.DictReader(stream))
    tables = {}
    for table, name in FILES.items():
        with gzip.open(Path("data") / name) as stream:
            tables[table] = json.load(stream)[1]
    return records, tables


def main(out):
    records, tables = inputs()
    grouped = reconcile(records, tables)
    write(
        out / "summary.csv",
        "table price wearer lots keys equal_without_cap_keys ineligible before_level_check conversion effect_or_limit other_stats weapon_or_stack other_slot head chest pair_keys pair_equal_lots pair_equal_keys",
        summary(grouped),
    )
    static = source(ENGINE / "fury-levels-m92-sources.json")
    assert set(static) == {"12.1.0.69587", "12.1.5.70783"}
    refs = list(references())
    exact = set(refs)
    print("reference_rows", len(refs), "reference_keys", len(exact))
    high = grouped["extra", "high"]
    assert all(identity(tables["extra"][int(r["key"])]) not in exact for r in high)
    write(
        out / "extra.csv",
        "equal_without_cap family keys rows elf_pair_rows panda_pair_rows dwarf_pair_rows",
        extra_groups(high, tables["extra"], static),
    )
    checks = list(probes(grouped["base", "within"], tables["base"], static, exact))
    write(
        out / "probes.csv",
        "key item slot rows example_capture realm lot cheapest_copper dbc addon cause drop tuning cap bonus preview_item_id",
        checks,
    )
    print("keys", Counter(r[10] for r in checks))
    print("lots", Counter(r[10] for r in checks for _ in range(r[3])))
    print("cap_groups", len({tuple(r[8:15]) for r in checks if r[10] == "cap"}))
    print("preview_ids", sorted({r[1] for r in checks if r[-1]}))
    print("exact_reference_keys", 0)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("run without -O")
    main(Path(sys.argv[1]))
