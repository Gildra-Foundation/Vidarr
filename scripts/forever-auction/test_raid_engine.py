import json
from pathlib import Path
import unittest

from loot_sources import locations
from player_gear import Worn
from raid_engine import REVISION, missing_summons, required
from set_effects import missing_threshold
from variants import raid_effects, raid_items


class RaidEngineTest(unittest.TestCase):
    def test_request_switches_for_location_equipment_and_bags(self):
        def request(*zones, worn=0, owned=0):
            player = dict(equipment=dict(items=[dict(id=worn)]))
            return dict(locations=zones, profile=dict(raid=dict(parties=[dict(players=[player])])),
                        owned=[dict(id=owned)])
        self.assertFalse(required(request()))
        self.assertFalse(required(request("scholomance", worn=14629)))
        self.assertTrue(required(request("scholomance", "hyjal-summit")))
        self.assertTrue(required(request(worn=278239)))
        self.assertTrue(required(request(owned=278239)))
        for ident in (278614, 278659, 278668):
            self.assertTrue(required(request(worn=ident)))
            self.assertTrue(required(request(owned=ident)))
        for row in raid_effects()["items"] + raid_effects()["owned"]:
            self.assertTrue(required(request(worn=row["id"])))
            self.assertTrue(required(request("scholomance", owned=row["id"])))

    def test_raid_coverage_and_no_unconfirmed_companion_drop(self):
        source = json.loads(Path(__file__).with_name("raid-wowhead.json").read_bytes())
        # The API identity snapshot and the live combat database have distinct revisions.
        proof = json.loads(Path(__file__).with_name("raid-proof.json").read_bytes())
        self.assertIn(f"https://raw.githubusercontent.com/wowsims/forever/{source['revision']}/assets/database/db.json", proof["hashes"])
        ids = {i["id"] for i in raid_effects()["items"]}
        self.assertEqual(len(ids), 51)
        self.assertEqual(ids, {r["id"] for r in source["records"] if not r["ownedOnly"]})
        drops = [d["id"] for z in locations().values() for d in z["drops"]]
        self.assertTrue(all(drops.count(i)==1 for i in ids))
        self.assertNotIn(278476, drops)
        self.assertTrue(all(str(e["buffId"]) in source["spells"]
                            for i in raid_effects()["items"] for e in i.get("itemEffects", [])))

    def test_raid_hotfix_114977(self):
        items = {item["id"]: item for item in raid_items()}
        self.assertEqual(len(items), 258)
        mantle = items[278263]["scalingOptions"]["0"]
        self.assertEqual((mantle["ilvl"], mantle["stats"]["3"], mantle["stats"]["2"]), (68, 26, 11))
        for ident, speed in [(278669, 3.3), (278661, 3.4), (278202, 3.2), (278217, 3.7)]:
            self.assertEqual(items[ident]["weaponSpeed"], speed)
        self.assertEqual(REVISION, Path(__file__).with_name("reference").joinpath("build-raid.sh").read_text().split("revision=")[1].splitlines()[0])

    def test_summon_boundaries(self):
        gear = [Worn(i) for i in (18202,18203,18204,18205)]
        self.assertFalse(missing_summons([], gear[:3]))
        self.assertEqual(missing_summons([], gear), ["eskhandar"])
        self.assertEqual(missing_summons(gear, [Worn(278551)]), ["eskhandar","whelpling"])
        self.assertEqual(missing_summons([Worn(278551)], []), ["whelpling"])
        self.assertTrue(missing_threshold({261:3}, {261:4}))
        self.assertTrue(missing_threshold({261:4}, {261:2}))
        self.assertFalse(missing_threshold({261:2}, {261:3}))
