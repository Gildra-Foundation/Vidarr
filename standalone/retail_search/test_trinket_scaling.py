"""Reproduce the Midnight squish mismatch without changing market item tuples."""

import json
import os
from hashlib import sha256
from pathlib import Path
import re
import unittest

from .ring_upgrades import PROFILES
from .simc_live import check_report, simulate_report

ROOT = (
    Path(__file__).resolve().parents[2] / "apps/web/tests/auction/completion/fixtures"
)
SNAPSHOTS = ("eu-20261225-0022", "us-20261225-0018")


def load(snapshot, name):
    return json.loads((ROOT / snapshot / "trinkets" / (name + ".json")).read_bytes())


class TrinketScaling(unittest.TestCase):
    def test_exact_unmodified_control_vs_live_bonus_variant(self):
        for snapshot in SNAPSHOTS:
            (control,) = (
                r
                for r in load(snapshot, "trinket.references")
                if r["offer"]["itemId"] == 245855
            )
            offer = control["offer"]
            self.assertEqual(
                (offer["contextId"], offer["bonusIds"], offer["modifiers"]), (0, [], [])
            )
            self.assertEqual(
                (control["itemLevel"], control["requiredLevel"]), (220, 90)
            )
            self.assertEqual(
                {s["type"]: s["value"] for s in control["stats"]},
                dict(INTELLECT=62, STRENGTH=62, AGILITY=62),
            )
            for prefix in ("", "frost-"):
                (base,) = (
                    v
                    for v in load(snapshot, prefix + "trinketrefs.scores")["variants"]
                    if v["itemId"] == 245855
                )
                actual = [
                    v
                    for v in load(snapshot, prefix + "trinket.scores")["variants"]
                    if v["itemId"] == 245855
                ]
                self.assertIn(base, actual)
                self.assertEqual(
                    (base["itemLevel"], base["stats"]), (48, dict(stragiint=9))
                )
                if snapshot.startswith("us"):
                    (other,) = (v for v in actual if v["key"] != base["key"])
                    self.assertEqual(
                        (other["itemLevel"], other["stats"]), (220, dict(stragiint=62))
                    )

    @unittest.skipUnless(
        os.getenv("GILDRA_ROTATION_SIMC") and os.getenv("SIMC_SOURCE"),
        "requires live SimC and DBC",
    )
    def test_derived_level_reproduces_independent_deck_stats_proc_and_dps(self):
        source = Path(os.environ["SIMC_SOURCE"])
        db = (source / "engine/dbc/generated/item_data.inc").read_text()
        match = re.search(
            r'"Darkmoon Deck: Blood", 245855, [^,]+, [^,]+, [^,]+, (\d+), 90,', db
        )
        self.assertIsNotNone(match)
        self.assertEqual(match[1], "220")
        for spec, (name, digest) in PROFILES.items():
            profile = source / "profiles/MID2" / name
            self.assertEqual(sha256(profile.read_bytes()).hexdigest(), digest)
            for slot in ("trinket1", "trinket2"):

                def sample(suffix, level, primary):
                    data = simulate_report(
                        os.environ["GILDRA_ROTATION_SIMC"],
                        profile,
                        {slot: ",id=245855,source=local" + suffix},
                        100,
                        34001,
                    )
                    score = check_report(data, spec, {}, 100, 34001, 120)
                    actor = data["sim"]["players"][0]
                    item = actor["gear"][slot]
                    self.assertEqual(
                        (item["id"], item["ilevel"], item["stragiint"]),
                        (245855, level, primary),
                    )
                    buffs = [
                        (b["name"], b["uptime"])
                        for b in actor["buffs"]
                        if b.get("spell") == 1245025 and b.get("uptime", 0) > 0
                    ]
                    self.assertTrue(buffs)
                    return score, buffs

                plain = sample("", 48, 9)
                corrected = sample(",ilevel=" + match[1], 220, 62)
                independent = sample(",bonus_id=13669", 220, 62)
                self.assertEqual(corrected, independent)
                self.assertNotEqual(plain[0]["dps"], corrected[0]["dps"])
