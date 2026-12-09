import copy
import unittest
from types import SimpleNamespace

from native_hand_controls import bind, checked_row, read_table, STANDARD_TABLE, STANDARD_HASH
from native_mobs import TYPES
from variants import MarketCatalog


class LokseyTests(unittest.TestCase):
    def setUp(self):
        self.item = dict(id=274292, name="Houndmaster Boomerang", icon="inv_weapon_shortblade_10",
                         type=14, rangedWeaponType=4, weaponSpeed=1.8, reqLvl=31, phase=1, quality=3,
                         sources=[dict(drop=dict(difficulty=1,npcId=3974,zoneId=796))], mobTypes=[1],
                         scalingOptions={"0":dict(randPropPoints=6,weaponDamageMin=27,weaponDamageMax=51,
                              unroundedDps=21.712612,stats={"2":4,"14":4,"15":4},ilvl=36,
                              mobTypeStats=[dict(mobTypes=[1],stats={"14":9,"15":9})])})
        self.catalog = MarketCatalog([copy.deepcopy(self.item)], [])
        self.controls = read_table(STANDARD_TABLE,STANDARD_HASH)["controls"]

    def table(self, spec, targets, extra=None):
        engine,race,gear = self.controls[spec]
        player = SimpleNamespace(catalog=self.catalog,request={"encounter":{"targets":targets}})
        swap = dict(slot="Ranged",item={"id":274292})
        return bind(spec,engine,{"race":race},dict(gear) | (extra or {}),player,None,[swap])[3]

    def test_all_supported_creatures_and_presets(self):
        for spec in ("rogue-combat","warrior-fury"):
            for code,name in TYPES.items():
                with self.subTest(spec=spec,target=code):
                    table = self.table(spec,[{"mobType":"MobType"+name}])
                    row = checked_row(table,self.catalog,"spec",spec,"ranged",274292,274292,target=code)
                    self.assertEqual(row["stats"],{"attackPower":13 if code==1 else 4,"stamina":4})
                    self.assertEqual(self.catalog.items[274292],self.item)

    def test_reject_target_reuse_and_other_slot(self):
        table = self.table("rogue-combat",[{"mobType":"MobTypeBeast"}])
        for spec,target,slot in [("rogue-combat",3,"ranged"),("rogue-combat",True,"ranged"),
                                 ("rogue-combat",1,"main_hand"),("warrior-fury",1,"ranged")]:
            with self.subTest(spec=spec,target=target,slot=slot),self.assertRaises(ValueError):
                checked_row(table,self.catalog,"spec",spec,slot,274292,274292,target=target)

    def test_reject_unmeasured_context(self):
        beast = {"mobType":"MobTypeBeast"}
        for targets in ([],[beast,beast],[{}],[{"mobType":"MobTypeUnknown"}]):
            with self.assertRaises(ValueError):
                self.table("rogue-combat",targets)
        with self.assertRaises(ValueError):
            self.table("hunter-marksmanship",[beast])
        with self.assertRaises(ValueError):
            self.table("rogue-combat",[beast],{"ranged":274293})

    def test_catalog_changes_rejected(self):
        beast = [{"mobType":"MobTypeBeast"}]
        table = self.table("warrior-fury",beast)
        self.catalog.items[274292]["scalingOptions"]["0"]["mobTypeStats"][0]["stats"]["14"] = 99
        with self.assertRaises(ValueError):
            self.table("warrior-fury",beast)
        with self.assertRaises(ValueError):
            checked_row(table,self.catalog,"spec","warrior-fury","ranged",274292,274292,target=1)
