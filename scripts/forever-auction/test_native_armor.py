import json
import unittest
from unittest.mock import patch

from native_armor import ARMOR, BONUS, FILE, placements, reviewed, verified_stats
from market_stats import market_components


class BonusArmor(unittest.TestCase):
    def test_exact_slot_and_profile_only(self):
        raw={ARMOR:44,BONUS:70}
        for spec,engine in (("warrior-fury","spec"),("paladin-retribution","paladin")):
            self.assertEqual(verified_stats(raw,engine,spec,18689,"back"),{ARMOR:114})
        self.assertEqual(raw,{ARMOR:44,BONUS:70})
        for spec,engine,ident,slot in (
            ("rogue-combat","spec",18689,"back"),
            ("warrior-fury","spec",18689,"wrist"),
            ("warrior-fury","spec",999991,"back"),
            ("paladin-retribution","spec",18689,"back"),
            ("warrior-fury","paladin",18689,"back")):
            with self.assertRaises(ValueError):
                verified_stats(raw,engine,spec,ident,slot)
        for amount in (True,69,70.0):
            with self.assertRaises(ValueError):
                verified_stats({BONUS:amount},"spec","warrior-fury",18689,"back")

    def test_no_market_or_unscoped_conversion(self):
        raw={BONUS:70}
        with self.assertRaisesRegex(ValueError,"StatBonusArmor"):
            market_components(verified_stats(raw,"spec",None,18689,None),"spec")
        self.assertEqual(verified_stats({ARMOR:2},"spec",None,18689,None),{ARMOR:2})

    def test_every_reviewed_placement(self):
        rows=placements()
        self.assertEqual((len(rows),len({r[1] for r in rows})),(90,25))
        for spec,ident,slot,amount in rows:
            engine="paladin" if spec=="paladin-retribution" else "spec"
            converted=verified_stats({BONUS:amount},engine,spec,ident,slot)
            self.assertEqual(market_components(converted,engine),{"armor":amount})

    def test_malformed_or_changed_evidence(self):
        doc=json.loads(FILE.read_bytes())
        for key in ("native","reference","catalog","placements"):
            with self.assertRaises(ValueError):
                reviewed(doc|{key:None})
        with patch("pathlib.Path.read_bytes",side_effect=FileNotFoundError):
            with self.assertRaises(ValueError):
                verified_stats({BONUS:70},"spec","warrior-fury",18689,"back")

    def test_scoped_row_preserves_other_components_and_unknown_stats_fail(self):
        from native_loot import passive_row
        from variants import MarketCatalog
        from market_stats import INVENTORY
        strength = INVENTORY["marketStatIndices"]["StatStrength"]
        stats = {str(ARMOR):44,str(BONUS):70,str(strength):12}
        item = dict(id=18689,name="Cloak",type=4,scalingOptions={"0":dict(stats=stats)})
        catalog = MarketCatalog([item],[])
        def evaluate(**scope):
            return passive_row(catalog,18689,"spec",[18689],**scope)["stats"]
        with self.assertRaisesRegex(ValueError,"StatBonusArmor"):
            evaluate()
        self.assertEqual(evaluate(spec="warrior-fury",slot="back"),dict(armor=114,strength=12))
        with self.assertRaisesRegex(ValueError,"Unverified bonus armor"):
            evaluate(spec="rogue-combat",slot="back")
        stats["999999"]=1
        with self.assertRaisesRegex(ValueError,"Unknown or repeated"):
            evaluate(spec="warrior-fury",slot="back")
