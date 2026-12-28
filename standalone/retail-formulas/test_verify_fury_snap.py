"""Artificial cooldown and Mountain Thane aggregate reports only."""

import unittest

import verify_fury_blast as blast
import verify_fury_cooldowns as cd
import verify_fury_rotation as base
import verify_fury_snap as verify
from test_verify_fury_abandon import fixture as abandon_fixture
from test_verify_fury_blast import fixture as blast_fixture


def fixture(profile, control):
    report = blast_fixture(profile, control)
    player = report["sim"]["players"][0]
    extra = abandon_fixture(profile, "thane", control)["sim"]["players"][0]
    player["stats"].extend(
        s
        for s in extra["stats"]
        if s["name"] in ("crushing_blow", "bloodbath", "bloodbath_dot")
    )
    actions = {s["name"]: s for s in player["stats"]}
    blow = actions["crushing_blow"]
    blow["children"].append(
        dict(
            name=base.CRUSHING_LIGHTNING,
            id=435791,
            compound_amount=175,
            num_executes=dict(mean=17.5),
        )
    )
    blow["compound_amount"] += 175
    # Snap grants one extra stack per Recklessness activation. All fourteen
    # are represented here as successful grants with matching Blast casts.
    added = 14 * control.snap_induction
    buff = next(b for b in player["buffs"] if b["name"] == "thunder_blast")
    buff["start_count"] += added
    tb = actions["thunder_blast"]
    tb["num_executes"]["mean"] += added
    bolt = tb["children"][0]
    bolt["num_executes"]["mean"] += added * 0.4
    bolt["compound_amount"] += added * 4
    tb["compound_amount"] += added * 4

    # Synthetic grants average 9 for Clap and 12 for Blast due to the
    # Recklessness window. Cover 9 additional Rampages with the gains.
    player["gains"] = extra["gains"]
    player["gains"][1]["rage"]["actual"] -= added * 12
    player["gains"].extend(
        [
            dict(name="thunder_clap", rage=dict(count=40, actual=360, overflow=0)),
            dict(
                name="thunder_blast",
                rage=dict(count=30 + added, actual=(30 + added) * 12, overflow=0),
            ),
        ]
    )
    rampage = actions["rampage"]
    rampage["num_executes"]["mean"] += 9
    rampage["resource_gain"]["rage"].update(count=21, actual=1680)
    data = player["collected_data"]
    data["resource_lost"]["rage"]["mean"] += 720
    for field in ("combat_end_resource", "resource_overflowed"):
        data[field] = extra["collected_data"][field]
    data["dps"]["mean"] = (
        sum(s.get("compound_amount", 0) for s in player["stats"]) / cd.SECONDS
    )
    return report


class SnapReference(unittest.TestCase):
    def test_choice_signatures_and_priorities(self):
        def bits(text):
            alphabet = (
                "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
            )
            return "".join(format(alphabet.index(c), "06b")[::-1] for c in text)

        for health in cd.HEALTH:
            texts = []
            for branch, snap, flash in verify.MODES:
                ctl = verify.Control(health, snap, flash)
                text = verify.actor("low", branch, ctl)
                self.assertIn("112281:1/112285:1/119139:1\n", text)
                self.assertIn(
                    "117400:1/117413:1/117389:1/117382:1"
                    + "/118833:1" * snap
                    + "/117394:1" * flash
                    + "\n",
                    text,
                )
                self.assertNotIn("112301:", text)
                self.assertIn(f"enemy_fixed_health_percentage={health}\n", text)
                self.assertEqual("actions+=/execute" in text, health == 15)
                self.assertIn("actions+=/recklessness\nactions+=/avatar\n", text)
                self.assertEqual(text.count("actions+=/bloodbath"), 2)
                self.assertEqual(text.count("actions+=/thunder_blast"), 3)
                texts.append(text[text.index("actions=auto_attack") :])
                # Node offsets after each replacement, ordered by M70 node ID.
                expected = bits(blast.TALENTS[1, 0])
                for i, value in (
                    (238, "1100"),
                    (282, "1100"),
                    (286, "110100"),
                    (339, "110110" if snap else "110100" if flash else "0"),
                ):
                    self.assertEqual(expected[i], "0")
                    expected = expected[:i] + value + expected[i + 1 :]
                self.assertEqual(bits(ctl.talents).rstrip("0"), expected.rstrip("0"))
            self.assertEqual(len(set(texts)), 1)
        for branch, ctl in (
            ("slayer", verify.Control(15, 1, 0)),
            ("thane", verify.Control(100, 1, 1)),
        ):
            with self.assertRaises(ValueError):
                verify.actor("low", branch, ctl)

    def test_sources_and_replacement_hits(self):
        for health in cd.HEALTH:
            for branch, snap, flash in verify.MODES:
                ctl = verify.Control(health, snap, flash)
                row = verify.reference(fixture("high", ctl), "high", branch, ctl)
                self.assertAlmostEqual(row["simc_crushing_blow_dps"] * cd.SECONDS, 1200)
                self.assertAlmostEqual(
                    row["simc_lightning_strike_crushing_blow_dps"] * cd.SECONDS, 175
                )
                self.assertAlmostEqual(
                    row["simc_bloodbath_ticks_per_s"] * cd.SECONDS, 60
                )
                self.assertAlmostEqual(
                    row["simc_blast_from_snap_per_s"] * cd.SECONDS, 14 * snap
                )
                self.assertAlmostEqual(
                    row["simc_blast_from_bloodthirst_and_bloodbath_per_s"] * cd.SECONDS,
                    35,
                )
                self.assertAlmostEqual(
                    row["simc_blast_forced_lightning_per_s"] * cd.SECONDS, 30 * flash
                )
                self.assertAlmostEqual(
                    row["simc_blast_random_lightning_per_s"] * cd.SECONDS,
                    30 * 0.325 + 14 * 0.4 * snap,
                )
                self.assertAlmostEqual(
                    row["simc_thunder_blast_rage_per_cast_with_warmup"], 12
                )
                self.assertEqual(set(verify.sources(row, ctl)), verify.SOURCES)

    def test_invalid_children_and_proc_counts(self):
        ctl = verify.Control(15, 1, 0)
        report = fixture("low", ctl)
        child = next(
            s
            for s in report["sim"]["players"][0]["stats"]
            if s["name"] == "crushing_blow"
        )["children"][-1]
        child["id"] = 0
        with self.assertRaises(ValueError):
            verify.reference(report, "low", "thane", ctl)
        row = verify.reference(fixture("low", ctl), "low", "thane", ctl)
        with self.assertRaisesRegex(ValueError, "regular Blast"):
            verify.sources(dict(row, simc_blast_granted_per_s=0), ctl)
        with self.assertRaisesRegex(ValueError, "Blast lightning"):
            verify.sources(
                dict(row, simc_lightning_strike_thunder_blast_per_s=0),
                verify.Control(15, 0, 1),
            )


if __name__ == "__main__":
    unittest.main()
