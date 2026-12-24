import unittest
from .simc_live import check_report, MANIFEST


class Report(unittest.TestCase):
    def setUp(self):
        self.options = dict(
            threads=1,
            desired_targets=1,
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
            valid_fight_style=True,
            specialization="Blood Death Knight",
            gear=dict(finger1=dict(encoded_item="ring,id=5,gem_id=240890")),
            collected_data=dict(dps=dict(count=10, mean=40000, mean_std_dev=500)),
        )
        self.data = dict(
            git_revision=MANIFEST["revision"],
            sim=dict(targets=[{}], options=self.options, players=[self.actor]),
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

    def test_scenario_identity(self):
        from .encounters import PRESETS

        sim = self.data["sim"]
        self.options["desired_targets"] = 5
        with self.assertRaises(ValueError):
            self.read()
        with self.assertRaises(ValueError):
            PRESETS["aoe"].check(sim)
        sim["targets"] = [{}] * 5
        PRESETS["aoe"].check(sim)
        sim["targets"] = [{}]
        self.options["desired_targets"] = 1
        for key, event in [
            (
                "waves",
                dict(name="adds_4_0", type="adds", first=15, cooldown=40, duration=15),
            ),
            (
                "movement",
                dict(
                    name="movement_0_14",
                    type="movement_distance",
                    first=10,
                    cooldown=900,
                ),
            ),
            (
                "downtime",
                dict(
                    name="invulnerable_0_0",
                    type="invulnerable",
                    first=10,
                    cooldown=900,
                    duration=10,
                ),
            ),
        ]:
            with self.subTest(key=key):
                encounter = PRESETS[key]
                self.assertNotIn("fight_style=Patchwerk", encounter.arguments())
                sim["raid_events"] = [event]
                encounter.check(sim)
                with self.assertRaises(ValueError):
                    self.read()
                for field in event:
                    sim["raid_events"] = [dict(event, **{field: None})]
                    with self.assertRaises(ValueError):
                        encounter.check(sim)
        sim["raid_events"] = [dict(name="tank_heal", type="heal", cooldown=5)]
        with self.assertRaises(ValueError):
            self.read()
        self.actor["role"] = "tank"
        self.read()
        sim["raid_events"][0]["cooldown"] = 10
        with self.assertRaises(ValueError):
            self.read()

    def test_invalid_fight_style_and_route(self):
        from .encounters import PRESETS

        self.actor["valid_fight_style"] = False
        with self.assertRaises(ValueError):
            self.read()
        route = PRESETS["route"]
        sim = self.data["sim"]
        self.options.update(fight_style="DungeonRoute", max_time=2700, fixed_time=False)
        sim["statistics"] = dict(simulation_length=dict(min=12, max=26))
        sim["raid_events"] = [
            dict(name=f"Pull_{i}", type="pull", cooldown=delay, saved_duration=10)
            for i, delay in enumerate((1, 4), 1)
        ]
        route.check(sim)
        sim["statistics"]["simulation_length"]["max"] = 5400
        with self.assertRaises(ValueError):
            route.check(sim)
        sim["statistics"]["simulation_length"]["max"] = 26
        sim["raid_events"].pop()
        with self.assertRaises(ValueError):
            route.check(sim)
