"""Rebuild the reviewed Forever raid supplement from public boss tables."""
import argparse
import raid_data
import hashlib
import html
import json
from pathlib import Path
import re
from urllib.request import urlopen

HERE = Path(__file__).resolve().parent
REV = 'b493565a7fd2627997bb742643b360eb11ef4d6d'
DB = f'https://raw.githubusercontent.com/wowsims/forever/{REV}/assets/database/db.json'
FINDER = 'https://wowforeverraid.com/raid-loot'
TBC = 'https://wowtbc.gg/warcraftforever/loot-tables/raids/'
NEVER = 'https://www.neverff.com/wow-forever/raids/'


def key(name):
    return re.sub('[^a-z0-9]', '', html.unescape(name).lower())


def review(folder):
    hashes = {}

    def fetch(name, url):
        path = folder / name
        if not path.exists():
            with urlopen(url, timeout=40) as response:
                path.write_bytes(response.read())
        data = path.read_bytes()
        hashes[url] = hashlib.sha256(data).hexdigest()
        return data.decode()

    data = json.loads(fetch('pin', DB))
    db = {i['id']: i for i in data['items']}
    zones = {key(z['name']): z['id'] for z in data['zones'] if z.get('instanceType') == 2}
    finder = fetch('finder', FINDER)
    raids = {}
    gear = {}
    effects = {}
    for slug, roster in json.loads((HERE/'raid-evidence.json').read_bytes()).items():
        zone = zones[key(roster['name'])]
        path = slug.replace('onyxias', 'onyxia-s') + '/'
        url = TBC + path
        raw = fetch(slug+'.json', url.replace('.gg/', '.gg/page-data/')+'page-data.json')
        page = json.loads(raw)['result']['pageContext']
        raid, = page['loot']
        if key(raid['raid']) != key(roster['name']).removeprefix('the'):
            raise ValueError(slug)
        tables = {key(b['name']): set(b['items']) for b in raid['bosses']}
        records = {row['id']: row for row in page['gearData']}
        never = fetch('www-'+slug, NEVER+slug)
        others = {key(re.search('<b>(.*?)</b>', b)[1]): set(map(int, re.findall(r'id="tip-(\d+)"', b)))
                  for b in re.findall('<article class="rlt-row">(.*?)</article>', never, re.S)}
        bosses = {}
        for boss in roster['encounters']:
            k = key(boss)
            block, = [b for b in re.findall('data-lf-boss="(.*?)</section>', finder, re.S)
                      if key(re.search('<h3>(.*?) <small>', b)[1]) == k]
            anchor = block.split('"')[0]
            refs = {url: tables[k], FINDER+'#'+anchor: set(map(int, re.findall(r'data-id="(\d+)"', block))),
                    NEVER+slug: others.get(k, set())}
            if slug == 'onyxias-lair':
                refs[DB] = {i for i, row in db.items() if any(
                    s.get('drop', {}).get('npcId') == 10184 and s['drop'].get('zoneId') == zone
                    for s in row.get('sources', []))}
            rows = []
            for i in sorted(set.union(*refs.values())):
                sources = [n for n, ids in enumerate(refs.values()) if i in ids]
                item = db.get(i)
                reason = None
                if not item:
                    reason = 'outsideCombatDB'
                elif i in tables[k] and (key(records[i]['name']) != key(item['name'])
                        or records[i]['ilvl'] != item['scalingOptions']['0']['ilvl']):
                    reason = 'identityConflict'
                elif len(sources) == 1 and sources[0] != 0:
                    reason = 'needsCorroboration'
                # Wild God's Blessing grants +47 spell damage against Beasts.
                # b493565 only contains its Nature resistance.
                elif i == 291869:
                    reason = "unmodeledBeastDamage"
                elif item.get('itemEffects') or item.get('setId') or item.get('procRate'):
                    effects[i] = item
                else:
                    if i in gear:
                        raise ValueError(f'Review shared item {i}')
                    gear[i] = item
                rows.append(dict(id=i, refs=sources, **({"supplement":"effects"} if i in effects else {}), **({'excluded': reason} if reason else {})))
            bosses[boss] = dict(urls=list(refs), rows=rows)
        raids[slug] = dict(zoneId=zone, bosses=bosses)
    return dict(hashes=hashes, raids=raids), dict(items=list(gear.values())), dict(items=list(effects.values()), owned=[db[278476]])


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('folder', type=Path)
    parser.add_argument('--write', action='store_true')
    args = parser.parse_args()
    args.folder.mkdir(exist_ok=True)
    proof, gear, effects = review(args.folder)
    # Keep historical identity and drop-source checks reproducible even after an ilvl change.
    path = args.folder / ("combat-" + raid_data.REVISION)
    if not path.exists():
        with urlopen(raid_data.URL, timeout=40) as response:
            raw = response.read()
        raid_data.combat_items(raw)
        path.write_bytes(raw)
    db = raid_data.combat_items(path.read_bytes())
    for name, result in (("raid-proof", proof), ("raid-items", raid_data.refresh(gear, db)),
                         ("raid-effects", raid_data.refresh(effects, db))):
        out = HERE/(name+'.json')
        if args.write:
            out.write_text(json.dumps(result, indent=2, ensure_ascii=False)+'\n')
        elif json.loads(out.read_bytes()) != result:
            raise SystemExit('Review changed '+name)
