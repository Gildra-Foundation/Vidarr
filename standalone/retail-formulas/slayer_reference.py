"""Measure the stock Slayer priorities restricted to the charge control's actions."""

import csv
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
from charge_reference import talents
from rage_reference import reference


def priorities():
    names = {
        line.split("=/")[1]
        for line in Path("tests/rage.simc").read_text().splitlines()
        if line.startswith("actions+=/")
    }
    result = ["actions=auto_attack", "actions+=/run_action_list,name=slayer"]
    with open("apl.tsv") as src:
        for row in csv.DictReader(src, delimiter="\t"):
            if (
                row["spec"] == "72"
                and row["list"] == "slayer"
                and row["action"] in names
            ):
                opt = "" if row["options"] == "-" else "," + row["options"]
                result.append(f'actions.slayer{row["mode"]}/{row["action"]}{opt}')
    return result


def evaluate(case):
    mask, rating = case
    return dict(
        mask=mask,
        **reference(
            (180, rating),
            extra=[talents(mask), *priorities()],
            seed_offset=32000 + mask * 1000,
        ),
    )


if __name__ == "__main__":
    with ThreadPoolExecutor(3) as pool:
        rows = list(
            pool.map(evaluate, [(mask, r) for mask in [0, 1, 7] for r in [0, 550]])
        )
    writer = csv.DictWriter(sys.stdout, fieldnames=rows[0].keys(), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
