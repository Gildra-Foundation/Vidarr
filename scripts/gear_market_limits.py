"""Export shared base equipment caps from the two pinned retail builds."""

import json
from pathlib import Path

from gear_market_classes import public_rows

BUILDS = ("12.1.0.69587", "12.1.5.70783")
OUT = (
    Path(__file__).resolve().parents[1]
    / "apps/web/data/wow/auction-enhancements/equipment-limits.json"
)


def extract(lines):
    versions = {b: {} for b in BUILDS}
    for line in lines:
        build, key, flags, count = json.loads(line)
        rows = versions[build]
        if key in rows or not key or int(count) <= 0:
            raise ValueError("invalid equipment limit")
        rows[key] = (int(flags), int(count))
    first, second = versions.values()
    if not first or not second:
        raise ValueError("missing equipment limits")
    caps = {
        key: count
        for key, (flags, count) in sorted(first.items())
        if flags == 1 and second.get(key) == (flags, count)
    }
    return dict(builds=BUILDS, quantities=caps)


if __name__ == "__main__":
    data = extract(public_rows(f"""
    BEGIN READ ONLY;
    SELECT json_build_array(b.version,i.row_id,i.payload->>'Flags',i.payload->>'Quantity')
    FROM catalog_db2_rows i JOIN game_builds b ON b.id=i.build_id
    WHERE b.product_id=1 AND b.version IN ('{BUILDS[0]}','{BUILDS[1]}')
    AND i.table_name='ItemLimitCategory' AND i.locale='en_US'
    AND i.source_artifact_id IS NOT NULL;
    COMMIT;
    """))
    OUT.write_text(json.dumps(data, separators=(",", ":")) + "\n")
    print(len(data["quantities"]))
