"""Compile equipment data and independently export native evidence from M49."""

import argparse
from collections import Counter, defaultdict
import csv
from pathlib import Path
from .rounded_weapon import pages
from .market_effects import digest
from .market_metadata import COVERAGE, reconcile

BUILD = "12.1.0.69587"


def tables(source, out):
    def read(name):
        text = (source / "engine/dbc/generated" / (name + ".inc")).read_text()
        if "wow build " + BUILD not in text:
            raise ValueError("unexpected client build")
        return text.splitlines()

    print("gear-v1", BUILD, file=out)
    for line in read("item_data"):
        if not line.startswith('  { "'):
            continue
        row = line.rsplit('"', 1)[1].split(",")
        if len(row) != 31:
            raise ValueError("invalid item layout")
        colors = [int(x.strip(" {}")) for x in row[21:24]]
        print(
            "i",
            int(row[1]),
            int(bool(int(row[2], 0) & 0x80000)),
            int(row[26]),
            int(row[7]),
            int(row[8]),
            *colors,
            file=out,
        )
    for line in read("item_effect"):
        if line.startswith("  { "):
            key, spell, item, index, trigger, group, cd, gcd = map(
                int, line.split("}")[0].strip(" {").split(",")
            )
            print("e", key, item, index, spell, trigger, group, cd, gcd, file=out)


def reference(root, binary, probes, verified, out):
    build = digest(verified)

    def visitor(name, plan):
        extra, results = pages(probes / (name + ".input.json"), build)
        requests = {r["key"]: r for r in extra["variants"]}
        if {**extra, "variants": plan["variants"]} != plan:
            raise ValueError("profile drift")

        def emit(req, row, status):
            if req["key"] in results:
                newer, state = results[req["key"]]
                if (
                    requests[req["key"]] != req
                    or state != status
                    or bool(newer.get("nativeNoItemEffects"))
                    != bool(row.get("nativeNoItemEffects"))
                ):
                    raise ValueError("probe drift")
                row = {**row, "nativeItemEffectsV1": newer.get("nativeItemEffectsV1")}
            fields = [name, req["key"], req["change"]["itemId"], status]
            if status == "native_resolved":
                e = row["enhancements"]
                fields.extend(
                    [
                        int(row["uniqueEquipped"]),
                        row["setId"],
                        e["requiredProfessionId"],
                        e["requiredProfessionRank"],
                        *e["socketColors"],
                        e["socketCount"],
                        e["socketBonusId"],
                    ]
                )
                effects = row.get("nativeItemEffectsV1")
                if bool(effects) == bool(row.get("nativeNoItemEffects")):
                    raise ValueError((name, req["key"], "ambiguous effects"))
                fields.append(len(effects["handlers"]) if effects else 0)
                for spell in effects["spells"] if effects else []:
                    fields.extend(
                        spell[k]
                        for k in (
                            "spellId",
                            "trigger",
                            "group",
                            "cooldownMs",
                            "groupCooldownMs",
                        )
                    )
            print(*fields, file=out)

        return emit

    with COVERAGE.open() as f:
        result = reconcile(root, digest(binary), csv.DictReader(f), False, visitor)
    if len(result) != 80:
        raise ValueError("incomplete replay")


def compare(req, baseline, reference, answer):
    prefix, sep, gear = answer.rstrip().partition(" gear ")
    if (
        prefix != baseline.rstrip()
        or req[:3] != prefix.split(None, 3)[:3]
        or req[1:4] != reference[:3]
    ):
        raise ValueError("identity or M55 result drift")
    status = reference[3]
    if status in ("invalid_level", "native_error"):
        reason = (
            " fallback UnknownTuning"
            if status == "native_error"
            else " fallback OutOfRange("
        )
        if sep or len(reference) != 4 or reason not in prefix:
            raise ValueError("unexpected fallback")
        return Counter(fallback=1)
    if status != "native_resolved" or not sep or " stats " not in prefix:
        raise ValueError("missing equipment")
    values = gear.split()
    if (
        len(reference) < 14
        or (len(reference) - 14) % 5
        or values[:8] != reference[4:12]
        or prefix.split()[10] != reference[12]
    ):
        raise ValueError("equipment mismatch")
    if values[8:] != reference[14:]:
        raise ValueError(f"spell mismatch {values[8:]} vs {reference[14:]}")
    return Counter(
        accepted=1,
        unique=int(values[0]),
        sets=int(int(values[1]) != 0),
        professions=int(int(values[2]) != 0),
        socketed=int(int(values[7]) != 0),
        spells=int(len(values) > 8),
        records=(len(values) - 8) // 5,
        native_handlers=int(int(reference[13]) != 0),
    )


def audit(requests, baseline, reference, answers, out):
    totals = defaultdict(Counter)
    with requests.open() as a, baseline.open() as b, reference.open() as c, answers.open() as d:
        for i, (r, base, ref, ans) in enumerate(zip(a, b, c, d, strict=True), 1):
            req = r.split()
            try:
                totals[req[1]].update(compare(req, base, ref.split(), ans))
            except ValueError as exc:
                raise ValueError(f"row {i} {req}") from exc
    combined = sum(totals.values(), Counter())
    if (
        len(totals) != 80
        or combined["accepted"] != 423108
        or combined["fallback"] != 2037
    ):
        raise ValueError("incomplete replay")
    keys = "accepted fallback unique sets professions socketed spells records native_handlers".split()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["snapshot", "spec", *keys])
    for name, row in sorted(totals.items()):
        writer.writerow([*name.split("."), *[row[k] for k in keys]])
    print(combined)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    commands = p.add_subparsers(required=True)
    for fn, names in (
        (audit, ["requests", "baseline", "reference", "answers"]),
        (tables, ["source"]),
        (reference, ["root", "binary", "probes", "verified"]),
    ):
        cmd = commands.add_parser(fn.__name__)
        for arg in names + ["output"]:
            cmd.add_argument(arg, type=Path)
        cmd.set_defaults(fn=fn)
    opts = vars(p.parse_args())
    output = opts.pop("output")
    tmp = output.with_suffix(".tmp")
    with tmp.open("w") as out:
        opts.pop("fn")(**opts, out=out)
    tmp.replace(output)
