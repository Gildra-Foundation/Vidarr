"""Bind the roster to pinned DBC and APL data at build time."""

from collections import defaultdict
import csv
import json
import re


def token(name):
    name = name.split(" (desc=")[0].lower().replace("'", "")
    return re.sub("[^a-z0-9]+", "_", name).strip("_")


def emit_roster(root, manifest, book, spells, talents, line):
    records = list(
        csv.DictReader(
            (root / "specializations.tsv").read_text().splitlines(), delimiter="\t"
        )
    )
    ids = [r["id"] for r in records]
    if len(set(ids)) != len(ids) or set(ids) != manifest["specs"].keys():
        raise ValueError("Incomplete or duplicate specialization")
    priorities = defaultdict(list)
    for row in csv.DictReader(
        (root.parent / "apl.tsv").read_text().splitlines(), delimiter="\t"
    ):
        if row["spec"] not in ids:
            raise ValueError("Unknown APL specialization")
        priorities[row["spec"]].append(row["action"])
    line("pub static ROSTER:&[roster::Blueprint]=&[")
    for row in sorted(records, key=lambda r: int(r["id"])):
        key = row["id"]
        spec = int(key)
        cls, name = manifest["specs"][key]
        entries = [t for t in talents if spec in t["specs"] and t["spell"]]
        known = {x["spell"] for x in book if x["cls"] == cls and x["spec"] in (0, spec)}
        known.update(t["spell"] for t in entries)
        anchors = list(map(int, row["anchors"].split()))
        if len(set(anchors)) != 2 or not set(anchors) <= known.intersection(spells):
            raise ValueError(("Wrong anchor spells", name))
        candidates = defaultdict(set)
        for i in known.intersection(spells):
            candidates[token(spells[i]["name"])].add(i)
        resources = row["resources"].split()
        if not resources or len(set(resources)) != len(resources):
            raise ValueError(("Invalid resources", name))
        line(
            f'roster::Blueprint{{id:{spec},role:roster::Role::{row["role"]},primary:roster::Primary::{row["primary"]},'
        )
        line(
            "resources:&["
            + ",".join("roster::Resource::" + r for r in resources)
            + "],"
        )
        line(
            f'anchors:{anchors},mechanic:{json.dumps(row["mechanic"],ensure_ascii=False)},'
        )
        line(
            f'talents:&{sorted(t["entry"] for t in entries)},priority_rows:{len(priorities[key])},actions:&['
        )
        for action in sorted(set(priorities[key])):
            line(
                f"roster::Action{{name:{json.dumps(action)},candidates:&{sorted(candidates[action])}}},"
            )
        line("]},")
    line("];")
