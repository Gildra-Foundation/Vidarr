"""Cross-reference remaining ForeverSims exclusions with WoWSims' compiled registry."""
import argparse
import csv
from collections import Counter
import json
from pathlib import Path

from verify_item_registry import registry


def export(database, bundle, reports):
    rows = registry(bundle, database)
    with (reports/"forever-coverage.csv").open(encoding="utf-8-sig", newline="") as stream:
        coverage = list(csv.reader(stream, delimiter=";"))[1:]
    pending = []
    counts = Counter()
    for evidence, item in zip(coverage, rows, strict=True):
        ident, name, _, n, examples, reason = evidence
        if int(ident) != item["id"] or name != item["name"] or bool(reason) == bool(examples):
            raise ValueError(f"Different catalog row {ident}")
        if examples:
            if int(n) != len(examples.split(" | ")) or item["effects"]:
                raise ValueError(f"Unexpected effect in measured set {ident}")
            continue
        if n != "0":
            raise ValueError(f"Unverified placements for {ident}")
        key = ("registered" if item["registered"] else "noHandler") if item["effects"] else "noItemEffect"
        counts[key] += 1
        status = {"registered": "Есть обработчик", "noHandler": "Обработчик не зарегистрирован",
                  "noItemEffect": "Нет записей itemEffects"}[key]
        pending.append([ident, name, reason, status, " | ".join(map(str, item["effects"]))])
    if counts != {"registered": 86, "noHandler": 99, "noItemEffect": 72}:
        raise ValueError("Unexpected coverage or primary engine registry")
    with (reports/"remaining.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream, delimiter=";")
        writer.writerow(["ID", "Предмет", "Ограничение ForeverSims", "Регистрация в WoWSims", "ID эффектов"])
        writer.writerows(pending)
    print(json.dumps(counts, sort_keys=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("database", "bundle", "reports"):
        parser.add_argument("--"+key, type=Path, required=True)
    export(**vars(parser.parse_args()))
