import unittest

from .fury90_import import BATCH, SNAPSHOT, read, extract


class ArchivedSlayer(unittest.TestCase):
    def setUp(self):
        self.raw = read(SNAPSHOT)
        self.trees = read(BATCH + "specializations.json")
        self.reports = [read(BATCH + n) for n in ("v0-750.json", "v1-3000.json")]

    def profile(self):
        return extract(self.raw, self.trees, self.reports)[0]

    def test_only_gameplay_fields_and_original_neck(self):
        profile = self.profile()
        self.assertIn("race=maghar_orc\n", profile)
        self.assertIn(
            "neck=,id=273781,bonus_id=6652/12699/12834/13439/13668\n", profile
        )
        self.assertEqual(profile.count(",id="), 16)
        self.assertEqual(profile.count(",enchant_id=7983"), 1)
        self.raw["profile"] = "forbidden"
        self.raw["equipment"]["character"] = {"name": "forbidden"}
        for r in self.reports:
            r["sim"]["players"][0]["name"] = "forbidden"
        self.assertEqual(profile, self.profile())

    def test_mismatched_combat_evidence(self):
        actor = self.reports[1]["sim"]["players"][0]
        for field, value in (("talents", "other"), ("level", 81), ("race", "human")):
            old = actor[field]
            actor[field] = value
            with self.assertRaisesRegex(ValueError, "build"):
                self.profile()
            actor[field] = old
        actor["gear"]["off_hand"]["encoded_item"] = ",id=268214"
        with self.assertRaisesRegex(ValueError, "gear"):
            self.profile()

    def test_reject_duplicate_and_unverified_augmentations(self):
        gear = self.raw["equipment"]["equipped_items"]
        gear.append(gear[0])
        with self.assertRaisesRegex(ValueError, "slot"):
            self.profile()
        gear.pop()
        gear[0]["sockets"] = [{"item": {"id": 1}}]
        with self.assertRaisesRegex(ValueError, "socket"):
            self.profile()
        del gear[0]["sockets"]
        next(i for i in gear if i["slot"]["type"] == "OFF_HAND")["enchantments"].clear()
        with self.assertRaisesRegex(ValueError, "enchantment"):
            self.profile()
