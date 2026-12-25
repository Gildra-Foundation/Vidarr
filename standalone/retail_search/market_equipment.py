"""Export owned equipment and relevant ItemSetSpell rows for archived role markets."""

import csv
import gzip
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "apps/web/tests/auction/completion/fixtures"
BUILDS = ("12.1.0.69587", "12.1.5.70783")


def fetch(ids):
    if not ids or not all(type(i) is int and i > 0 for i in ids):
        raise ValueError("invalid equipment identifiers")
    sql = f"""
BEGIN READ ONLY;
SET LOCAL statement_timeout='30s';
SELECT json_build_array(b.version,r.table_name,r.source_artifact_id,r.row_id,
CASE r.table_name
WHEN 'Item' THEN json_build_array(r.payload->>'ClassID',r.payload->>'SubclassID',r.payload->>'InventoryType')
WHEN 'ItemSparse' THEN json_build_array(r.payload->>'Flags_0',r.payload->>'ItemSet',r.payload->>'LimitCategory')
WHEN 'ItemSetSpell' THEN json_build_array(r.payload->>'ItemSetID',r.payload->>'Threshold',r.payload->>'SpellID',r.payload->>'ChrSpecID',r.payload->>'TraitSubTreeID')
END)
FROM catalog_db2_rows r JOIN game_builds b ON b.id=r.build_id
WHERE b.product_id=1 AND b.version IN ('{BUILDS[0]}','{BUILDS[1]}') AND r.locale='en_US'
AND (r.table_name='ItemSetSpell' OR (r.table_name IN ('Item','ItemSparse') AND r.row_id IN ({','.join(map(str,sorted(ids)))})));
COMMIT;
"""
    output = subprocess.run(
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
    )
    records = {b: {} for b in BUILDS}
    sources = {b: {} for b in BUILDS}
    for line in output.stdout.splitlines():
        build, table, source, key, raw = json.loads(line)
        if not source or sources[build].setdefault(table, source) != source:
            raise ValueError("ambiguous artifact")
        group = records[build].setdefault(table, {})
        if key in group:
            raise ValueError("duplicate table row")
        values = list(map(int, raw))
        if table == "ItemSparse":
            values[0] = bool(values[0] & 0x80000)
        group[key] = values
    data = records[BUILDS[0]]
    if data != records[BUILDS[1]]:
        raise ValueError("client versions disagree")
    if (
        set(data["Item"]) != ids
        or set(data["ItemSparse"]) != ids
        or len(data["ItemSetSpell"]) != 2971
    ):
        raise ValueError("incomplete client tables")
    return sources, data


def main():
    with gzip.open(FIXTURES / "role-market-m41.json.gz") as f:
        actors = json.load(f)["controls"]
    ids = {r["item"]["id"] for a in actors for r in a["equipment"]}
    sources, data = fetch(ids)
    with (ROOT / "docs/gildra-engine/market-sets-m56.csv").open() as f:
        sets = {int(r["set_id"]) for r in csv.DictReader(f)}
    equipped = {i: [*data["Item"][i], *data["ItemSparse"][i]] for i in ids}
    sets.update(v[4] for v in equipped.values() if v[4])
    spells = {key: [] for key in sets}
    for key, threshold, spell, spec, tree in sorted(data["ItemSetSpell"].values()):
        if key in sets:
            spells[key].append([threshold, spell, spec, tree])
    print(
        len(ids),
        len(sets),
        sum(map(bool, spells.values())),
        sum(map(len, spells.values())),
    )
    target = FIXTURES / "role-equipment-m57.json"
    target.write_text(
        json.dumps(
            dict(sources=sources, equipped=equipped, spells=spells),
            sort_keys=True,
            separators=(",", ":"),
        )
        + "\n"
    )


if __name__ == "__main__":
    main()
