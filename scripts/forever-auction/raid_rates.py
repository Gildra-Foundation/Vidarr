"""Reconcile saved 60.tools and NeverFF WoW Forever raid pages with verified routes."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT.parents[1] / 'apps/web/data/wow/forever/raid-rates.json'


def snapshot(folder, provider, slug, refresh):
    path = folder / f'{provider}-{slug}.html'
    if refresh:
        url = ('https://www.60.tools/raids/' if provider == '60' else
               'https://www.neverff.com/wow-forever/raids/') + slug
        with urlopen(url, timeout=30) as response:
            path.write_bytes(response.read())
    return path.read_text()


def observations(page):
    for anchor, section in re.findall(r'<section class="dg-boss" id="reported-([^"]+)">(.*?)</section>', page, re.S):
        boss = re.search(r'<h3>([^<]+)</h3>', section)[1]
        for row in re.findall(r'<tr>(.*?)</tr>', section, re.S):
            item = re.search(r'href="/items/(\d+)-', row)
            sample = re.search(r'title="(\d+) of (\d+) kills"', row)
            if item and sample:
                seen, kills = map(int, sample.groups())
                if not 0 < seen <= kills:
                    raise ValueError((boss, item[1], seen, kills))
                yield (boss, int(item[1])), dict(seen=seen, kills=kills, anchor=anchor)


def percentages(page):
    for section in re.findall(r'<article class="rlt-row">(.*?)</article>', page, re.S):
        boss = re.search(r'<b>([^<]+)</b>', section)[1]
        for row in re.findall(r'<li class="dgi">(.*?)</li>', section, re.S):
            item = re.search(r'id="tip-(\d+)"', row)
            rate = re.search(r'class="dgi-chance">Drop chance: ([\d.]+)%', row)
            if item and rate and 0 < float(rate[1]) <= 100:
                yield (boss, int(item[1])), dict(percent=float(rate[1]))


def build(folder, refresh):
    result = {}
    for location, raid in json.loads((ROOT/'verified-loot.json').read_text())['sources'].items():
        if raid['kind'] != 'raid':
            continue
        slug = 'onyxia-s-lair' if location == 'onyxias-lair' else location
        counts = dict(observations(snapshot(folder, '60', slug, refresh)))
        rates = dict(percentages(snapshot(folder, 'never', location, refresh)))
        if not counts or not rates:
            raise ValueError(f'Check source markup for {location}')
        records = {}
        coverage = Counter()
        for drop in raid['drops']:
            pair = drop['boss'], drop['id']
            # Reports can overlap. Prefer raw counts and never add samples together.
            record = counts.get(pair) or rates.get(pair)
            coverage['60.tools' if pair in counts else 'NeverFF' if record else 'unknown'] += 1
            if record:
                boss = drop['npcId'] or f"encounter-{drop['encounterId']}"
                records[f"{boss}/{drop['id']}"] = record
        print(location, coverage)
        result[location] = records
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', type=Path)
    parser.add_argument('--refresh', action='store_true')
    args = parser.parse_args()
    args.folder.mkdir(exist_ok=True, parents=True)
    data = build(args.folder, args.refresh)
    OUTPUT.write_text(json.dumps(data, indent=2, sort_keys=True)+'\n')
