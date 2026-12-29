"""Validate each measured stage against the reservation for its pinned source."""

import csv
from pathlib import Path
import sys
import re

HERE = Path(__file__).resolve().parent
MIB = 1024**2
rows = {}
for line in (HERE / "tests.txt").read_text().splitlines():
    match = re.search(
        r"((?:eu|us)-[0-9-]+) (\d+) (\d+) (\d+) (\d+) (\d+) (\d+) (\d+)$", line
    )
    if match:
        name, realm, *values = match.groups()
        rows[name, realm] = tuple(map(int, values))
if len(rows) != 14:
    raise ValueError("missing intake dimensions")


def round_capacity(n):
    return 1 << (n - 1).bit_length()


def check(folder):
    measurements = []
    for f in ["allocations", "build1", "build2", "build3", "serial"]:
        with (folder / (f + ".csv")).open() as stream:
            observed = list(csv.DictReader(stream))
        expected = list(rows) if f == "allocations" else [("eu-20261225-0022", "1403")]
        if [(r["snapshot"], r["realm"]) for r in observed] != expected:
            raise ValueError("wrong market sequence")
        for r in observed:
            n, raw, offers, sums, payload, cap = rows[r["snapshot"], r["realm"]]
            scratch = max(
                32 * MIB, 2 * MIB + round_capacity(raw) + 384 * round_capacity(n)
            )
            values = {k: int(v) for k, v in r.items() if k not in ("snapshot", "realm")}
            if (values["workers"], values["groups"]) != (
                1 if f == "serial" else 8,
                256 if f == "allocations" else 1024,
            ):
                raise ValueError("wrong solver workload")
            if (values["offers"], values["distinct"], values["payload"]) != (
                offers,
                sums,
                payload,
            ):
                raise ValueError("wrong offers or changed storage layout")
            budgets = {
                "actor_peak": MIB // 4,
                "actor_live": MIB // 4,
                "tables_peak": 48 * MIB,
                "tables_live": 48 * MIB,
                "catalog_peak": scratch,
                "catalog_live": 2 * MIB,
                "prepare_peak": scratch,
                "prepare_live": cap,
                "payload": cap,
                "screen_peak": scratch,
                "plate_solver_peak": scratch,
                "control_screen_peak": sums * 4096,
                "control_batch_peak": scratch,
            }
            for field, bound in budgets.items():
                if not 0 < values[field] <= bound:
                    raise ValueError(
                        (r["snapshot"], r["realm"], field, values[field], bound)
                    )
            measurements.append(values)
    print("verified", len(measurements), "records for", len(rows), "markets")


if __name__ == "__main__":
    check(Path(sys.argv[1]) if len(sys.argv) > 1 else HERE)
