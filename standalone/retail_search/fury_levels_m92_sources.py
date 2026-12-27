"""Small public-fact extract from two archived Raidbots and Wago client versions."""

from collections import defaultdict
import csv
from hashlib import sha256
import gzip
import json
from pathlib import Path
import subprocess
import sys

from .fury81_probe import LOTS_HASH
from .market_equipment import BUILDS

DOCS = Path(__file__).resolve().parents[2] / "docs/gildra-engine"
SOURCE = DOCS / "fury-levels-m92-sources.json"
OFFICIAL = DOCS / "fury-levels-m92-previews.json"
A81 = "15f6dd67ffa57aa99fa265b67edbc6738c708b4df3d936ddff59f55c25b8d7e7"
A90 = "29b6c61dfc1266110c0a79123d9a1030752f7c34b2bcdb3a252b0dae314f8e97"
TSM = ("tsm69587", "tsm70783", "tsm71586")


def checked(path, expected):
    data = path.read_bytes()
    if sha256(data).hexdigest() != expected:
        raise ValueError(f"unverified {path.name}")
    return data


def key(r):
    return r["snapshot"], int(r["realm"]), int(r["auction"])


def lots(raw):
    def records(path, digest):
        text = gzip.decompress(checked(DOCS / path, digest)).decode()
        return {
            key(r): r
            for r in csv.DictReader(text.splitlines())
            if r.get("status", "disputed") == "disputed"
        }

    archived = records("fury81-allocations-disputed.csv.gz", A81)
    slayer = records("fury90-market-levels-disputed.csv.gz", A90)
    if (
        len(archived) != 6990
        or len(slayer) != 6985
        or not slayer.keys() <= archived.keys()
    ):
        raise ValueError("unexpected disputed lots")
    for market in map(json.loads, checked(raw, LOTS_HASH).splitlines()):
        for v in market["admitted"]:
            k = market["snapshot"], market["realm"], v["lot"][0]
            r = archived.pop(k, None)
            if r is None:
                continue
            c = v["change"]
            mods = {m["type"]: m["value"] for m in c["modifiers"]}
            if (v["key"], c["itemId"], mods.get(9), mods.get(28)) != (
                r["variantKey"],
                int(r["item"]),
                int(r["drop"] or 0) or None,
                int(r["tuning"] or 0) or None,
            ):
                raise ValueError("auction identity drift")
            if k in slayer and any(
                slayer[k][s] != r[s]
                for s in ("variantKey", "native", "drop", "tuning", *TSM)
            ):
                raise ValueError("different Slayer evidence")
            yield dict(
                snapshot=k[0],
                realm=k[1],
                auction=k[2],
                slayer=k in slayer,
                change=c,
                **{
                    name: int(r[name] or 0)
                    for name in ("item", "drop", "tuning", "native", "required", *TSM)
                },
            )
    if archived:
        raise ValueError("unmatched auctions")


def fetch(rows):
    bonuses = {b for r in rows for b in r["change"]["bonusIds"]}
    tuning = {str(r["tuning"]).zfill(12) for r in rows if r["tuning"]}
    bare = {r["item"] for r in rows if not r["change"]["bonusIds"]}
    sql = f"""
BEGIN READ ONLY;
SET LOCAL statement_timeout='15s';
SET LOCAL max_parallel_workers_per_gather=0;
WITH builds AS (
 SELECT id,version FROM game_builds WHERE product_id=1 AND version IN ('{BUILDS[0]}','{BUILDS[1]}')
), rules AS (
 SELECT b.version, d.bonus_id, d.payload, d.source_artifact_id FROM catalog_item_bonus_rules d
 JOIN builds b ON d.build_id=b.id
), used AS (
 SELECT * FROM rules WHERE bonus_id IN ({','.join(map(str,sorted(bonuses)))})
), expanded AS (
 SELECT * FROM used UNION SELECT * FROM rules WHERE bonus_id IN
 (SELECT (payload->>'applyBonusId')::int FROM used)
)
SELECT json_build_array(d.version,'rules',d.bonus_id,encode(a.content_hash,'hex'),
 jsonb_strip_nulls(jsonb_build_object('redirect',payload->'applyBonusId','drop',payload->'dropLevelCurve',
 'fixed',payload->'itemLevel','offset',payload->'levelOffset','level',payload->'level','curve',payload->'curveId')))
FROM expanded d JOIN catalog_source_artifacts a ON a.id=d.source_artifact_id WHERE a.source='raidbots'
UNION ALL
SELECT json_build_array(b.version,'curves',d.curve_id,encode(a.content_hash,'hex'),
 json_build_array(d.point_index,d.player_level,d.item_level))
FROM catalog_item_level_curve_points d JOIN builds b ON b.id=d.build_id
JOIN catalog_source_artifacts a ON a.id=d.source_artifact_id
WHERE a.source='raidbots' AND d.curve_id IN (SELECT (payload->'dropLevelCurve'->>'curveId')::int FROM expanded UNION SELECT (payload->>'curveId')::int FROM expanded)
UNION ALL
SELECT json_build_array(b.version,'tuning',d.record_key::int,
 encode(a.content_hash,'hex'),(d.payload->>'maxLevelSquish')::int)
FROM catalog_source_records d JOIN catalog_source_artifacts a ON a.id=d.artifact_id
JOIN builds b ON b.id=a.build_id WHERE a.source='raidbots' AND a.artifact_key='content-tuning.json'
AND d.record_key IN ({','.join(repr(x) for x in sorted(tuning))})
UNION ALL
SELECT json_build_array(b.version,d.table_name,d.row_key,encode(a.content_sha256,'hex'),
 CASE d.table_name WHEN 'CurvePoint' THEN json_build_array((payload->>'OrderIndex')::int,(payload->>'Pos_0')::int,(payload->>'Pos_1')::int)
 ELSE to_json((payload->>'CurveID')::int) END)
FROM catalog_item_reference_rows d JOIN builds b ON b.id=d.build_id
JOIN catalog_item_reference_sources a ON a.build_id=d.build_id AND a.table_name=d.table_name
WHERE (d.table_name='CurvePoint' AND payload->>'CurveID'='92181') OR (d.table_name='ItemSquishEra' AND d.row_key='2')
UNION ALL
SELECT json_build_array(b.version,'types',payload->>'ParentItemBonusListID',encode(a.content_hash,'hex'),
 json_build_array((payload->>'Type')::int,(payload->>'Value_0')::int,(payload->>'Value_1')::int,
 (payload->>'Value_2')::int,(payload->>'Value_3')::int))
FROM catalog_db2_rows d JOIN builds b ON b.id=d.build_id JOIN catalog_source_artifacts a ON a.id=d.source_artifact_id
WHERE d.locale='en_US' AND d.table_name='ItemBonus' AND a.source='wago_tools' AND
 ((payload->>'ParentItemBonusListID')::int IN ({','.join(map(str,sorted(bonuses)))}) OR
 (payload->>'ParentItemBonusListID')::int IN (SELECT bonus_id FROM expanded))
UNION ALL
SELECT json_build_array(b.version,'bare',d.row_id,encode(a.content_hash,'hex'),
 json_build_array((payload->>'ItemLevel')::int,(payload->>'ItemSquishEraID')::int,(payload->>'RequiredLevel')::int,
 (payload->>'PlayerLevelToItemLevelCurveID')::int,(payload->>'ItemLevelOffsetCurveID')::int))
FROM catalog_db2_rows d JOIN builds b ON b.id=d.build_id JOIN catalog_source_artifacts a ON a.id=d.source_artifact_id
WHERE d.locale='en_US' AND d.table_name='ItemSparse' AND d.row_id IN ({','.join(map(str,sorted(bare)))}) AND a.source='wago_tools';
COMMIT;
"""
    output = query(sql)
    data = {build: defaultdict(dict) for build in BUILDS}
    for build, kind, i, digest, value in map(json.loads, output.splitlines()):
        db = data[build]
        if db["sha256"].setdefault(kind, digest) != digest:
            raise ValueError("source version drift")
        if kind == "types":
            db["types"].setdefault(str(i), []).append(value)
        elif kind in ("curves", "CurvePoint"):
            db["curves"].setdefault(str(i) if kind == "curves" else "92181", []).append(
                value
            )
        elif db[kind].setdefault(str(i), value) != value:
            raise ValueError("inconsistent records")
    for db in data.values():
        for curve in db["curves"].values():
            curve.sort()
            if len({v[0] for v in curve}) != len(curve):
                raise ValueError("ambiguous curve order")
            curve[:] = [v[1:] for v in curve]
            if any(a[0] > b[0] for a, b in zip(curve, curve[1:])):
                raise ValueError("out of order client points")
        for group in db["types"].values():
            group.sort()
        if db["ItemSquishEra"] != {"2": 92181} or set(map(int, db["bare"])) != bare:
            raise ValueError("incomplete era data")
    return data


def query(sql):
    p = subprocess.run(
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
        stdout=subprocess.PIPE,
        check=True,
    )
    return p.stdout


def official(ids):
    """Use only the public numeric fields of the stored item API previews."""
    if not ids or not all(type(i) is int and i > 0 for i in ids):
        raise ValueError("invalid item IDs")
    sql = f"""
BEGIN READ ONLY;
SET LOCAL statement_timeout='15s';
SET LOCAL max_parallel_workers_per_gather=0;
WITH source AS (
 SELECT i.external_id::int AS id,v.item_level,v.attributes->>'source_build' AS build,
 v.attributes#>'{{preview_observations,en_US,preview}}' AS preview
 FROM game_entities i JOIN game_entity_versions e ON i.id=e.entity_id
 JOIN catalog_item_variants v ON v.item_version_id=e.id
 WHERE i.product_id=1 AND i.entity_type='item' AND i.external_id IN ({','.join(repr(str(n)) for n in sorted(ids))})
 AND v.attributes->>'projection'='official_preview_v1' AND v.attributes->>'source'='blizzard_api'
 AND v.attributes->>'source_build'='12.1.5.70077'
)
SELECT json_build_array(id,build,preview->'bonus_list',item_level)
FROM source WHERE (preview#>>'{{item,id}}')::int=id AND (preview#>>'{{level,value}}')::int=item_level
 AND (preview->>'context')::int=0 AND preview->>'modifiers' IS NULL;
COMMIT;
"""
    out = {}
    for i, build, bonuses, level in map(json.loads, query(sql).splitlines()):
        if not bonuses:
            continue
        if str(i) in out:
            raise ValueError("ambiguous preview")
        out[str(i)] = dict(build=build, bonusIds=bonuses, level=level)
    return out


if __name__ == "__main__":
    rows = list(lots(Path(sys.argv[1])))
    if sys.argv[2:] == ["--previews"]:
        source = json.loads(SOURCE.read_bytes())[BUILDS[0]]

        def fixed(r):
            for b in r["change"]["bonusIds"]:
                target = source["rules"].get(str(b), {}).get("redirect", b)
                if any(op[0] == 49 for op in source["types"][str(target)]):
                    return True
            return False

        data = official({r["item"] for r in rows if fixed(r)})
    else:
        data = fetch(rows)
    print(json.dumps(data, sort_keys=True, separators=(",", ":")))
