import unittest
from .simc_live import check_report, MANIFEST


class Report(unittest.TestCase):
    def setUp(self):
        self.options = dict(
            threads=1,
            vary_combat_length=0,
            seed=5,
            iterations=11,
            fight_style="Patchwerk",
            max_time=120,
            fixed_time=True,
            dbc=dict(version_used="Live", Live=dict(wow_version=MANIFEST["build"])),
        )
        self.actor = dict(
            level=90,
            specialization="Blood Death Knight",
            gear=dict(finger1=dict(encoded_item="ring,id=5,gem_id=240890")),
            collected_data=dict(dps=dict(count=10, mean=40000, mean_std_dev=500)),
        )
        self.data = dict(
            git_revision=MANIFEST["revision"],
            sim=dict(options=self.options, players=[self.actor]),
        )

    def read(self, spec=250):
        return check_report(
            self.data, spec, {"finger1": "ring,id=5,gem_id=240890"}, 10, 5, 120
        )

    def test_identity(self):
        self.assertEqual(self.read(), dict(n=10, seed=5, dps=40000, se=500))
        with self.assertRaises(ValueError):
            self.read(251)
        self.actor["specialization"] = "Beast Mastery Hunter"
        self.assertEqual(self.read(253)["n"], 10)
        self.actor["gear"]["finger1"]["encoded_item"] = "ring,id=5"
        with self.assertRaises(ValueError):
            self.read(253)

    def test_augmentation_personal_damage(self):
        ally = dict(specialization="Unknown", race="none", talents="")
        self.data["sim"]["players"].insert(0, ally)
        with self.assertRaises(ValueError):
            self.read()
        self.actor["specialization"] = "Augmentation Evoker"
        self.assertEqual(self.read(1473)["dps"], 40000)
        self.data["sim"]["players"].append(self.actor)
        with self.assertRaises(ValueError):
            self.read(1473)

    def test_drift(self):
        for key, value in dict(
            seed=6,
            iterations=10,
            threads=2,
            fixed_time=False,
            vary_combat_length=0.1,
            max_time=90,
            fight_style="DungeonSlice",
        ).items():
            with self.subTest(key=key):
                original = self.options[key]
                self.options[key] = value
                with self.assertRaises(ValueError):
                    self.read()
                self.options[key] = original
        self.options["dbc"]["version_used"] = "PTR"
        with self.assertRaises(ValueError):
            self.read()
