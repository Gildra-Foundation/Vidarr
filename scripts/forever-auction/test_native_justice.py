import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from calibrate import digest
from native_justice import ITEM_HASH, PATCH, TABLE, decode, expected, measurements, validate
from native_hand_controls import RANGED_HASH, RANGED_TABLE, read_table
import native_piercing
import native_regen
import native_utility


class JusticeControls(unittest.TestCase):
    def test_patch_and_fixed_target(self):
        item = dict(id=11815, name="Hand of Justice", icon="inv_jewelry_talisman_01", type=12,
                    reqLvl=53, phase=1, quality=3, unique=True, expansion=1,
                    sources=[dict(drop=dict(difficulty=1, npcId=9019, zoneId=1584))],
                    scalingOptions={"0": dict(randPropPoints=25, stats={"14": 12, "15": 12}, ilvl=58)},
                    itemEffects=[dict(buffId=15601, buffName="Hand of Justice (15600)",
                                      proc=dict(icdMs=2000, procChance=0.03))], creatureFamilies=[16])
        self.assertEqual(digest(item), ITEM_HASH)
        src = Path(__file__).parent
        self.assertEqual(hashlib.sha256((src / "justice.rs").read_bytes() +
                                        (src / "justice.patch").read_bytes()).hexdigest(), PATCH)
        with TemporaryDirectory() as tmp:
            bundle = Path(tmp)
            marker = bundle / "JUSTICE-REVISION"
            marker.write_text(PATCH + "\n")
            validate(bundle, item, {"targets": [{}]})
            for targets in ([], [{}, {}], [{"creatureFamily": 16}], [{"creatureFamily": 1}]):
                with self.assertRaises(ValueError):
                    validate(bundle, item, {"targets": targets})
            with self.assertRaises(ValueError):
                validate(bundle, item | {"itemEffects": []}, {"targets": [{}]})
            marker.write_text("classic")
            with self.assertRaises(ValueError):
                validate(bundle, item, {"targets": [{}]})

    def test_entire_measured_domain(self):
        old = {}
        for module in (native_regen, native_piercing, native_utility):
            for key, (_, trial, _, result) in module.measurements().items():
                old[key] = [trial, result]
        for spec, ident, _, _, trial, result in read_table(RANGED_TABLE, RANGED_HASH)["rows"]:
            old[spec, ident, "ranged"] = [trial, result]
        controls = measurements()
        self.assertEqual(len(controls), 185)
        self.assertEqual({key: record[:2] for key, record in controls.items()},
                         {k: v for k, v in old.items() if k[0] in
                          ("warrior-fury", "rogue-combat", "paladin-retribution")})
        self.assertTrue(all(old != new for _, old, new in controls.values()))

    def test_reject_changed_measurements(self):
        with self.assertRaises(ValueError):
            decode(TABLE.read_bytes() + b" ")
        key, (_, previous, _) = next(iter(measurements().items()))
        with self.assertRaises(ValueError):
            expected(*key, {"iterations": 749}, previous)
        with self.assertRaises(ValueError):
            expected("mage-fire", 11815, "trinket1", {}, previous)
