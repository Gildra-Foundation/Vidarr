import csv
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from . import fury90_passive as passive
from .fury90_combat import control, line
from .fury90_inputs import Item, Placement
from .fury90_outfits import Outfit

DOCS = Path(__file__).resolve().parents[2] / "docs/gildra-engine"


class Evidence(TestCase):
    def test_opening_thresholds_and_no_native_set_record(self):
        with (DOCS / "market-set-spells-m63.csv").open() as f:
            spells = list(csv.DictReader(f))
        with (DOCS / "market-sets-m56.csv").open() as f:
            records = {
                int(r["set_id"]): int(r["simc_records"]) for r in csv.DictReader(f)
            }
        for group, threshold in passive.THRESHOLDS.items():
            matches = [r for r in spells if int(r["set_id"]) == group]
            self.assertEqual(min(int(r["pieces"]) for r in matches), threshold)
            self.assertEqual(records[group], 0)

    def test_only_exact_matched_commands(self):
        with (DOCS / "fury90-passive-m95-pairs.csv").open() as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 76)
        jobs = set()
        for row in rows:
            self.assertEqual(row["enabled_dps"], row["disabled_dps"])
            self.assertEqual((row["n"], row["seed"]), ("20", "301901"))
            self.assertGreater(float(row["enabled_dps"]), 0)
            self.assertRegex(row["matched_sha256"], "^[a-f0-9]{64}$")
            jobs.add((row["command"], int(row["item"]), int(row["level"])))
        self.assertEqual(
            sha256(json.dumps(sorted(jobs)).encode()).hexdigest(), passive.MATCHED
        )

    def test_fail_closed_on_different_effect(self):
        v = dict(
            id=245751,
            set_id=1458,
            gildra_no_item_effects=False,
            gildra_item_handlers_v1=[],
            gildra_item_spells_v1=[336126, 0, 0, -1, -1],
        )
        self.assertEqual(passive.inactive(v), "medallion")
        for changed in (
            dict(id=1),
            dict(set_id=0),
            dict(set_id=9999),
            dict(gildra_no_item_effects=True),
            dict(gildra_item_spells_v1=[345231, 0, 1141, -1, 20000]),
            dict(gildra_item_spells_v1=v["gildra_item_spells_v1"] * 2),
            dict(gildra_item_handlers_v1=[1]),
            dict(gildra_item_handlers_v1=None),
        ):
            self.assertIsNone(passive.inactive({**v, **changed}))
        self.assertEqual(
            passive.inactive(
                dict(
                    v, id=123891, set_id=0, gildra_item_spells_v1=[226221, 5, 0, -1, -1]
                )
            ),
            "legacy",
        )
        self.assertEqual(
            passive.inactive(dict(set_id=560, gildra_no_item_effects=True)), "set"
        )
        self.assertIsNone(
            passive.inactive(dict(set_id=9999, gildra_no_item_effects=True))
        )


class FinalOutfit(TestCase):
    def setUp(self):
        self.variants = {}
        _, self.owned = control()
        with patch.object(passive, "candidates", return_value=self.variants):
            self.policy = passive.Passive(None)

    def placement(self, slot, ident, group=560, kind="set"):
        item = Item(ident, 74, (0, 0, 0, 49), 32, ())
        cmd = f"{slot.lower()}=,id={ident}"
        p = Placement(
            slot,
            str(ident),
            cmd,
            243,
            ((80, 2),),
            dict(itemId=ident, setId=group),
            None,
        )
        self.variants[slot, p.command, p.key, p.level] = (item, group, kind)
        return p

    def test_entire_outfit_with_retained_pieces(self):
        a, b = self.placement("HEAD", 111), self.placement("LEGS", 112)
        single = Outfit((a,), ())
        combined = Outfit((a, b), ())
        self.assertIsNotNone(self.policy.inputs(single, self.owned))
        self.assertEqual(
            self.policy.reasons(combined, self.owned), ("set threshold 560",)
        )
        self.assertIsNone(self.policy.inputs(combined, self.owned))
        self.policy._sets["LEGS"] = 560
        self.assertIsNone(self.policy.resolve(single, self.owned))
        other = self.placement("LEGS", 113, 563)
        self.assertIsNotNone(self.policy.inputs(Outfit((a, other), ()), self.owned))

    def test_no_partial_resolution_or_wrong_actor(self):
        a = self.placement("HEAD", 111)
        b = self.placement("LEGS", 112, 563)
        for p in (
            replace(b, key="stale"),
            replace(b, level=1),
            replace(b, equip={}),
            replace(b, command=b.command + ",bonus_id=1"),
            a,
        ):
            self.assertIsNone(self.policy.resolve(Outfit((a, p), ()), self.owned))
        self.assertIsNone(self.policy.resolve(Outfit((a,), ()), {}))

    def test_replaces_only_the_trinket_and_its_retained_effect(self):
        p = self.placement("TRINKET_1", 245751, 1458, "medallion")
        plan = Outfit((p,), ((p.slot, p.key, 2, 80),))
        fixed = self.policy.resolve(plan, self.owned)
        self.assertEqual((fixed.commands, fixed.cost), (plan.commands, plan.cost))
        self.assertIsNone(plan.inputs(self.owned))
        self.assertEqual(self.policy.resolve(fixed, self.owned), fixed)
        replacement = fixed.picks[0].item
        self.assertEqual(
            fixed.inputs(self.owned), line(self.owned, {p.slot: replacement})
        )
        self.assertEqual(fixed.inputs(self.owned).split()[-2:], ["0", "7983"])
        self.assertEqual(line(self.owned, {}).split()[-2:], ["321", "7983"])
