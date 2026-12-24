"""Export public Item class facts only. Never infer character eligibility from a base row."""

import gzip
import json
import hashlib
import subprocess
import sys
from pathlib import Path


def public_rows(sql):
    return subprocess.run(
        [
            "docker",
            "exec",
            "-i",
            "gildra-postgres-1",
            "psql",
            "-XqAt",
            "-v",
            "ON_ERROR_STOP=1",
            "-U",
            "gildra",
            "-d",
            "gildra",
        ],
        input=sql,
        text=True,
        capture_output=True,
        check=True,
    ).stdout.splitlines()


def main(root):
    manifest = json.loads((root / "manifest.json").read_text())
    ids = set()
    for entry in manifest["files"]:
        realm = entry["id"]
        if realm is None:
            continue
        if type(realm) is not int or realm <= 0:
            raise ValueError("invalid realm")
        raw = gzip.decompress((root / f"{realm}.json.gz").read_bytes())
        if hashlib.sha256(raw).hexdigest() != entry["sha256"]:
            raise ValueError("source changed")
        for lot in json.loads(raw)["auctions"]:
            if lot["item"].get("pet_species_id") or not lot.get("buyout"):
                continue
            sku = lot["item"]["id"]
            if type(sku) is not int or not 0 < sku <= 2147483647:
                raise ValueError("invalid item")
            ids.add(sku)
    versions = ["12.1.0.69587", "12.1.5.70783"]
    sql = f"""
    BEGIN READ ONLY;
    SET LOCAL statement_timeout='30s';
    WITH needed AS (SELECT unnest(ARRAY[{','.join(map(str,sorted(ids)))}]) AS id)
    SELECT json_build_array(i.row_id,b.version,(i.payload->>'ClassID')::integer,
      (i.payload->>'SubclassID')::integer,(i.payload->>'InventoryType')::integer)
    FROM needed n JOIN catalog_db2_rows i ON i.row_id=n.id
    JOIN game_builds b ON b.id=i.build_id
    WHERE b.product_id=1 AND b.version IN ('{versions[0]}','{versions[1]}')
    AND i.table_name='Item' AND i.locale='en_US' AND i.source_artifact_id IS NOT NULL
    ORDER BY i.row_id,b.version;
    COMMIT;
    """
    lines = public_rows(sql)
    facts = {sku: [None, None] for sku in sorted(ids)}
    for line in lines:
        sku, version, *fields = json.loads(line)
        slot = versions.index(version)
        if facts[sku][slot] is not None or not all(
            type(v) is int and v >= 0 for v in fields
        ):
            raise ValueError("invalid catalog facts")
        facts[sku][slot] = fields
    output = {
        "versions": versions,
        "sources": [f["sha256"] for f in manifest["files"] if f["id"]],
        "items": facts,
    }
    (root / "classes.json.gz").write_bytes(
        gzip.compress(json.dumps(output, separators=(",", ":")).encode(), mtime=0)
    )
    print(len(facts), len(lines), sum(a != b or a is None for a, b in facts.values()))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
