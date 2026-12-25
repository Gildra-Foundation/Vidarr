"""Reprobe effect-bearing variants on each eligible actor, keeping source stock separate."""

import argparse
from collections import Counter
from hashlib import file_digest, sha256
from .market_metadata import page_status
import json
from pathlib import Path
from .market_donors import identity, load_raw
from .hybrid_stats import actors


def flag(row):
    return (
        row.get("nativeNoItemEffects") is not True
        or row["inventoryType"] == 12
        or row["setId"] != 0
        or row["uniqueEquipped"]
        or (row["itemClassId"] == 2 and not row.get("weapon"))
    )


def digest(binary):
    with binary.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def select(
    source, controls, donors, binary, target, verify=None, partial=False, out=None
):
    totals = Counter()
    # Donors only identify candidates. Probe the actual actor before deciding
    # what the final item does. Missing donors are also sent to the simulator.
    flagged = set()

    def mark(name, req, row):
        if flag(row):
            flagged.add(identity(req))

    cache = load_raw(
        donors, source, controls, digest(binary), False, mark, coverage=totals
    )
    totals["distinct_flagged"] = len(flagged)
    if verify is None:
        target.mkdir()
    else:
        build = digest(verify)
    for region in ("eu-20261225-0622", "us-20261225-0018"):
        for _, slug, *_ in actors():
            path = region + "." + slug + ".input.json"
            original = json.loads((source / path).read_bytes())
            control = json.loads((controls / path).read_bytes())["variants"][0]
            rows = [control]
            for r in original["variants"]:
                if r == control:
                    continue
                key = identity(r)
                if key not in cache or key in flagged:
                    rows.append(r)
            totals["probes"] += len(rows)
            raw = json.dumps(
                {**original, "variants": rows}, separators=(",", ":")
            ).encode()
            if verify is None:
                (target / path).write_bytes(raw)
                continue
            if (target / path).read_bytes() != raw:
                raise ValueError(f"{path}: probe plan drift")
            probe = "isolated-main-hand-v1" if slug == "frost-death-knight" else ""
            folder = target / (region + "." + slug + ".pages")

            def record(req, row, status):
                print(
                    json.dumps(
                        dict(
                            snapshot=region,
                            spec=slug,
                            key=req["key"],
                            lots=req["lots"],
                            status=status,
                            itemId=row["itemId"],
                            setId=row.get("setId"),
                            unique=row.get("uniqueEquipped"),
                            sockets=(row.get("enhancements") or {}).get("socketCount"),
                            weaponGap=row.get("itemClassId") == 2
                            and not row.get("weapon"),
                            nativeNoItemEffects=row.get("nativeNoItemEffects", False),
                            **(
                                {"nativeItemEffectsV1": row["nativeItemEffectsV1"]}
                                if "nativeItemEffectsV1" in row
                                else {}
                            ),
                        ),
                        separators=(",", ":"),
                    ),
                    file=out,
                )

            for i in range(0, len(rows), 64):
                statuses = page_status(
                    folder / f"{i:05d}.json",
                    rows[i : i + 64],
                    sha256(raw).hexdigest(),
                    build,
                    partial,
                    probe,
                    record,
                    raw_version=2,
                )
                totals.update("probe_" + s for s in statuses)
    return totals


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    for name in ("source", "controls", "donors", "binary", "target"):
        p.add_argument(name, type=Path)
    p.add_argument("--verify", type=Path)
    p.add_argument("--partial", action="store_true")
    p.add_argument("--output", type=Path)
    args = p.parse_args()
    output = vars(args).pop("output")
    if args.verify and output:
        tmp = output.with_suffix(".tmp")
        with tmp.open("w") as out:
            totals = select(**vars(args), out=out)
        tmp.replace(output)
        print(totals)
    elif args.verify or output or args.partial:
        p.error("--verify requires --output")
    else:
        print(select(**vars(args)))
