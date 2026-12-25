"""Publish the complete M47 audit after the replay script has verified the scores."""

import argparse
import csv
import json
from pathlib import Path
from .hybrid_stats import actors
from .market_metadata import METADATA_ONLY
from .market_effects import digest


def report(root, binary, target):
    build = digest(binary)
    regions = {"eu": {1403, 1925}, "us": {11, 127, 1151, 3676, 3693}}
    rows = []
    for _, spec, *_ in actors():
        if spec in METADATA_ONLY:
            continue
        data = json.loads((root / (spec + ".audit.json")).read_bytes())
        if data["build"] != build or data["spec"] != spec:
            raise ValueError("wrong build or actor")
        missing = {(r, m) for r in regions for m in regions[r]}
        for audit in data["audits"]:
            market = audit["region"], audit["realm"]
            missing.remove(market)
            if type(audit["offers"]) is not bool:
                raise ValueError("missing stock status")
            if not audit["offers"]:
                rows.append([spec, *market, 0, "", "", "", "", "", "", ""])
                continue
            receipt = "receiptLossPct" in audit
            if receipt != ("receiptSeparated" in audit):
                raise ValueError("incomplete receipt")
            rows.append(
                [
                    spec,
                    *market,
                    1,
                    int(audit["warning"]),
                    int(audit["hit"]),
                    int(audit["upgrade"]),
                    audit["lossPct"],
                    int(receipt),
                    audit.get("receiptLossPct", ""),
                    int(audit["receiptSeparated"]) if receipt else "",
                ]
            )
        if missing:
            raise ValueError("incomplete realm coverage")
    if len(rows) != 266:
        raise ValueError("incomplete actors")
    with target.open("w") as f:
        out = csv.writer(f, lineterminator="\n")
        out.writerow(
            [
                "spec",
                "region",
                "realm",
                "offers",
                "modelWarning",
                "top5Hit",
                "aboveBase",
                "lossPct",
                "receipt",
                "receiptLossPct",
                "receiptSeparated",
            ]
        )
        out.writerows(sorted(rows))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for arg in ("root", "binary", "target"):
        p.add_argument(arg, type=Path)
    report(**vars(p.parse_args()))
