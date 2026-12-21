import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from dungeon_crosscheck import BASE, OUTPUT, identify, page_rows
from loot_catalog import MarketCatalog, VERIFIED


class IndependentDungeonTables(unittest.TestCase):
    def test_require_the_exact_page_boss_and_continuation(self):
        with TemporaryDirectory() as root:
            directory = Path(root)
            page = directory/"dire-maul.html"
            more = directory/"dire-maul.abcdef.json"
            content = (f'<link rel="canonical" href="{BASE}dire-maul">'
                       '<script type="application/json" id="lt-data">'
                       '{"slug":"dire-maul","more":"/loot/dire-maul.abcdef.json"}</script>'
                       '<section class="ltbg" data-boss="Guard Mol&#39;dar" data-lazy></section>')
            page.write_text(content)
            link = '<a href="/item/12-test">One &amp; two</a>'
            more.write_text(json.dumps({"Guard Mol'dar":link}))
            self.assertEqual(page_rows(directory,"dire-maul"),[("Guard Mol'dar",12,"One & two")])
            for bad in (content.replace("https://playfulls.com/","https://other.invalid/"),
                        content.replace("/loot/dire-maul.", "/loot/../dire-maul."),
                        content.replace("data-lazy",""),content.replace('data-boss','wrong')):
                page.write_text(bad)
                with self.assertRaises(ValueError):
                    page_rows(directory,"dire-maul")

    def test_require_client_identity_and_matching_item_creature_and_zone(self):
        item = dict(id=17707,name="Gem",type=2,reqLvl=49,scalingOptions={"0":{"ilvl":54}},
                    sources=[dict(drop=dict(zoneId=2100,npcId=12201))])
        catalog = MarketCatalog([item],[])
        npcs = {12201:dict(name="Princess Theradras",zoneId=2100)}
        record = dict(id=17707,edition="forever",icon=1,name=dict(en="Gem"),slotId=2,requiredLevel=49,level=54)
        def check(edit=None,boss="Princess Theradras",label="Gem",slug="maraudon"):
            return identify(slug,boss,17707,label,{17707:record | (edit or {})},catalog,npcs)
        self.assertEqual(check()["npcId"],12201)
        for edit in (dict(id=12),dict(level=55),dict(requiredLevel=0),dict(slotId=5),dict(icon=None),
                     dict(edition="retail"),dict(name=dict(en="Wrong"))):
            self.assertIsInstance(check(edit),str)
        for edit in (dict(slug="scholomance"),dict(boss="Other"),dict(label="Other")):
            self.assertIsInstance(check(**edit),str)

    def test_every_additional_route_matches_its_source_and_reviewed_pair(self):
        report = json.loads(OUTPUT.read_bytes())
        sources = json.loads(VERIFIED.read_bytes())["sources"]
        pairs=set()
        for slug,zone in report["locations"].items():
            actual=sorted([row["id"],row["npcId"]] for row in sources[slug]["drops"]
                          if row.get("evidence")==zone["source"])
            self.assertEqual(actual,zone["additions"])
            self.assertEqual(len(actual),zone["counts"].get("additional",0))
            self.assertEqual(zone["total"],sum(zone["counts"].values()))
            pairs.update((slug,i,npc) for i,npc in actual)
        self.assertEqual(len(pairs),232)
        self.assertIn(("alcaz-prison",276740,257016),pairs)
