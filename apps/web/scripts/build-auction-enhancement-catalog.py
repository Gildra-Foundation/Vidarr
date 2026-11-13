#!/usr/bin/env python3
"""Read-only, bounded DB2 snapshot. Uses existing container credentials without printing them.
Run from repository root. No imports, migrations or service changes.
"""
import hashlib, json, pathlib, subprocess, re, urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[3]
OUT = ROOT / 'apps/web/data/wow/auction-enhancements'
BUILD = '12.1.0.69587'
REVISION = '18428cd3902412abc8ee274d19567d603e674e66'

def query(sql):
    command = ['docker', 'exec', '-i', 'gildra-postgres-1', 'sh', '-c',
               'exec psql -X -qAt -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"']
    result = subprocess.run(command, input="BEGIN READ ONLY; SET LOCAL statement_timeout='30s';\n" + sql + ';\nCOMMIT;', text=True, capture_output=True, check=True)
    return [json.loads(line) for line in result.stdout.splitlines() if line]

def rows(table, condition='true'):
    return query("SELECT json_build_object('table',r.table_name,'id',r.row_id,'artifactId',r.source_artifact_id,'payload',r.payload) FROM catalog_db2_rows r JOIN game_builds b ON b.id=r.build_id WHERE b.version='" + BUILD + "' AND b.product_id=1 AND r.locale='en_US' AND r.table_name='" + table + "' AND (" + condition + ') ORDER BY r.row_id')

def ids(values):
    return ','.join(str(v) for v in sorted(set(int(v) for v in values))) or '0'

def main():
    native_url = f'https://raw.githubusercontent.com/simulationcraft/simc/{REVISION}/engine/dbc/generated/permanent_enchant.inc'
    native_bytes = urllib.request.urlopen(native_url, timeout=30).read()
    native_text = native_bytes.decode()
    if 'wow build ' + BUILD not in native_text: raise ValueError('native build mismatch')
    native_rules = [dict(zip(['enchantId','rank','itemClassId','inventoryMask','subclassMask'], [int(v,0) for v in match])) for match in re.findall(r'\{\s*(\d+),\s*(\d+),\s*(\d+),\s*(0x[0-9a-f]+),\s*(0x[0-9a-f]+),',native_text)]
    candidates = set()
    for profession in ['jewelcrafting', 'enchanting', 'leatherworking', 'tailoring', 'blacksmithing', 'engineering']:
        doc = json.loads((ROOT / f'apps/web/data/wow/professions/{profession}.json').read_text())
        for recipe in doc['recipes']:
            out = recipe.get('output', {})
            candidates.update(out.get('ranks', []))
            if out.get('item'): candidates.add(out['item'])
    data = []
    def take(table, condition='true'):
        found = rows(table, condition); data.extend(found); return [r['payload'] for r in found]
    sparse = take('ItemSparse', 'r.row_id IN (' + ids(candidates) + ')')
    take('Item', 'r.row_id IN (' + ids(candidates) + ')')
    links = take('ItemXItemEffect', "(r.payload->>'ItemID')::bigint IN (" + ids(candidates) + ')')
    effects = take('ItemEffect', 'r.row_id IN (' + ids(r['ItemEffectID'] for r in links) + ')')
    spells = [r['SpellID'] for r in effects]
    se = take('SpellEffect', "(r.payload->>'SpellID')::bigint IN (" + ids(spells) + ')')
    take('SpellEquippedItems', "(r.payload->>'SpellID')::bigint IN (" + ids(spells) + ')')
    gems = take('GemProperties', 'r.row_id IN (' + ids(r.get('Gem_properties', 0) for r in sparse) + ')')
    enchantids = [r['Enchant_ID'] for r in gems] + [r['EffectMiscValue_0'] for r in se if r.get('Effect') == '53']
    take('SpellItemEnchantment', 'r.row_id IN (' + ids(enchantids + [r['enchantId'] for r in native_rules]) + ')')
    take('ItemLimitCategory', 'r.row_id IN (' + ids(r.get('LimitCategory', 0) for r in sparse) + ')')
    # Capture quality links if they exist; empty tables remain an explicit coverage gap.
    crafting = [r['EffectMiscValue_0'] for r in se if r.get('Effect') in ('301', '288')]
    for table in ['CraftingDataEnchantQuality', 'CraftingDataItemQuality']:
        take(table, "(r.payload->>'CraftingDataID')::bigint IN (" + ids(crafting) + ')')
    # Raw rows retain artifact IDs; no connection strings or auth material enter this file.
    payload = {'schemaVersion': 1, 'build': BUILD, 'simcRevision': REVISION, 'nativeRulesSource': {'url':native_url,'sha256':hashlib.sha256(native_bytes).hexdigest()}, 'nativeRules':native_rules, 'candidateItemIds': sorted(candidates), 'rows': data}
    canonical = json.dumps(payload, sort_keys=True, separators=(',', ':'))
    payload['revision'] = hashlib.sha256(canonical.encode()).hexdigest()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'catalog.json').write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n')
    print(f'{len(data)} DB2 rows; {len(candidates)} candidate items; revision {payload["revision"]}')

if __name__ == '__main__': main()
