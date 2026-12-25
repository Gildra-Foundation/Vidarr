"""Verify the complete market tuning table against the pinned source and client rows."""

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

REVISION = "18428cd3902412abc8ee274d19567d603e674e66"
TABLE = "engine/dbc/generated/content_tuning.inc"
ROWS = [(6772, 0, 11, 90, 90, 0), (7492, 0, 11, 90, 90, 0)]


def client_rows():
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
    from gear_market_classes import public_rows

    records = public_rows("""
    BEGIN READ ONLY;
    SET LOCAL statement_timeout='30s';
    SELECT i.payload FROM catalog_db2_rows i JOIN game_builds b ON b.id=i.build_id
    WHERE b.product_id=1 AND b.version='12.1.5.70783' AND i.locale='en_US'
      AND i.source_artifact_id IS NOT NULL AND i.table_name='ContentTuning'
      AND i.row_id IN (6772,6919,7492) ORDER BY i.row_id;
    COMMIT;
    """)
    fields = "ID Flags ExpansionID MinLevelSquish MaxLevelSquish ILevel".split()
    return [tuple(int(row[k]) for k in fields) for row in map(json.loads, records)]


def rows(data, count):
    if f"<content_tuning_data_t, {count}>" not in data:
        raise ValueError("unexpected array length")
    result = [
        tuple(map(int, m.split(",")))
        for m in re.findall(r"^  \{ ([0-9, -]+) \},$", data, re.M)
    ]
    if len(result) != count:
        raise ValueError("unexpected row format")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--catalog", action="store_true")
    args = parser.parse_args()
    base = subprocess.check_output(
        ["git", "-C", args.source, "show", f"{REVISION}:{TABLE}"], text=True
    )
    if args.catalog and client_rows() != ROWS:
        raise ValueError("client rows changed")
    if rows((args.source / TABLE).read_text(), 2931) != sorted(rows(base, 2929) + ROWS):
        raise ValueError("unexpected market table changes")
    print("Verified 2929 original records and 2 market additions")
