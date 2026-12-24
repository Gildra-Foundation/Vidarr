"""Read the public equip restrictions for both catalog versions of market gear."""

import gzip
import json
import sys
from pathlib import Path

from gear_market_classes import public_rows

FIELDS = """AllowableClass AllowableRaces_0 AllowableRaces_1 RequiredSkill
RequiredSkillRank RequiredAbility MinFactionID RequiredHoliday Flags_0 Flags_1
LimitCategory ItemSet ExpansionID InventoryType""".split()


def main(root):
    classes = json.loads(gzip.decompress((root / "classes.json.gz").read_bytes()))
    versions = ["12.1.0.69587", "12.1.5.70783"]
    if classes["versions"] != versions:
        raise ValueError("unexpected build pair")
    ids = sorted(
        int(sku)
        for sku, pair in classes["items"].items()
        if any(row and row[0] in (2, 4) for row in pair)
    )
    fields = ",".join(f"i.payload->>'{key}'" for key in FIELDS)
    lines = public_rows(f"""
    BEGIN READ ONLY;
    SET LOCAL statement_timeout='60s';
    WITH needed AS (SELECT unnest(ARRAY[{','.join(map(str,ids))}]) AS id)
    SELECT json_build_array(i.row_id,b.version,{fields})
    FROM needed n JOIN catalog_db2_rows i ON i.row_id=n.id
    JOIN game_builds b ON b.id=i.build_id
    WHERE b.product_id=1 AND b.version IN ('{versions[0]}','{versions[1]}')
    AND i.table_name='ItemSparse' AND i.locale='en_US' AND i.source_artifact_id IS NOT NULL
    ORDER BY i.row_id,b.version;
    COMMIT;
    """)
    facts = {sku: [None, None] for sku in ids}
    for line in lines:
        sku, version, *values = json.loads(line)
        slot = versions.index(version)
        if facts[sku][slot] is not None or len(values) != len(FIELDS):
            raise ValueError("invalid requirements")
        # Preserve masks as decimal strings beyond JS safe integer precision.
        if all(v is not None and str(int(v)) == v for v in values):
            facts[sku][slot] = values
    data = dict(
        versions=versions, sources=classes["sources"], fields=FIELDS, items=facts
    )
    (root / "requirements.json.gz").write_bytes(
        gzip.compress(json.dumps(data, separators=(",", ":")).encode(), mtime=0)
    )
    print(len(ids), len(lines), sum(a != b or a is None for a, b in facts.values()))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
