"""Read published WoW Forever dungeon observations. No retail or generic game rates."""
import argparse
import html
import json
from pathlib import Path
import re

from loot_catalog import VERIFIED, ZONES, key

NAMES = {"the-deadmines":"deadmines", "the-stockade":"stormwind-stockade",
         "excavation-site":"excavation-site-wetlands", "the-drowned-city":"drowned-city",
         "kroldok-stronghold":"krol-dok-stronghold"}
BASE = "https://www.neverff.com/wow-forever/dungeons/"


def extract(slug, page, drops):
    source = NAMES.get(slug, slug)
    if re.findall(r'<link rel="canonical" href="([^"]+)"', page) != [BASE+source]:
        raise ValueError(f"Wrong Forever dungeon page for {slug}")
    lookup = {}
    for drop in drops:
        lookup.setdefault((drop["id"], key(drop["boss"])), set()).add(drop["npcId"])
    articles = re.findall(r'<article id="boss-(\d+)" class="dgb">(.*?)</article>', page, re.S)
    if not articles:
        raise ValueError(f"No boss records for {slug}")
    result = {}
    for anchor, section in articles:
        totals = re.findall(r'<p class="dgb-kills">Drop chances from ([0-9,]+) kills\.</p>', section)
        headings = re.findall(r'<h3>(.*?)</h3>', section)
        if len(totals) != 1 or len(headings) != 1:
            continue
        kills = int(totals[0].replace(",", ""))
        # A separate Rare badge is not part of the name. Never trim a
        # literal suffix or infer the chance of meeting this boss on a run.
        badge = '<span class="dgb-rare">Rare</span>'
        rare = headings[0].endswith(badge)
        boss = key(html.unescape(re.sub(r"<[^>]*>", "", headings[0].removesuffix(badge))))
        for cell in re.findall(r'<li class="dgi">(.*?)</li>', section, re.S):
            ids = re.findall(r' id="tip-(\d+)"', cell)
            rates = re.findall(r'<span class="dgi-chance">Drop chance: (\d+(?:\.\d+)?)%</span>', cell)
            if len(ids) != 1 or len(rates) != 1 or kills <= 0:
                continue
            item = int(ids[0])
            npcs = lookup.get((item,boss),set())
            percent = float(rates[0])
            if len(npcs) != 1 or not 0 < percent <= 100:
                continue
            npc, = npcs
            record = [percent, kills, int(anchor)] + ([1] if rare else [])
            if result.setdefault(f"{npc}/{item}", record) != record:
                raise ValueError(f"Conflicting observations for {npc}/{item}")
    return dict(source=source, samples=result)


def build(directory):
    sources = json.loads(VERIFIED.read_bytes())["sources"]
    result = {}
    for slug in ZONES:
        page = (directory/(NAMES.get(slug,slug)+".html")).read_text()
        result[slug] = extract(slug, page, sources[slug]["drops"])
    return result


if __name__ == "__main__":
    OUT = Path(__file__).resolve().parents[2]/"apps/web/data/wow/forever/observed-rates.json"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pages", type=Path, required=True)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    result = build(args.pages)
    print("Observed NPC/item pairs", sum(len(r["samples"]) for r in result.values()),
          "dungeons", sum(bool(r["samples"]) for r in result.values()))
    if args.write:
        OUT.write_text(json.dumps(result, sort_keys=True, separators=(",",":"))+"\n")
    elif result != json.loads(OUT.read_bytes()):
        raise SystemExit("Published observations changed")
