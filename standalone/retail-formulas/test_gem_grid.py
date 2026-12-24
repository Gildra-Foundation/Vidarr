import unittest
from unittest.mock import patch
import amethyst
import gem_grid as g


class GemGrid(unittest.TestCase):
    def test_exact_swaps_and_weapons(self):
        for profile, count in (("MID1", 7), ("MID2", 3)):
            batch = g.PROFILES[profile]
            lines = list(g.lines(profile))
            self.assertEqual(len(set(lines)), 32)
            baseline = list(map(float, lines[0].split()[:4]))
            for row, line in zip(g.rows(profile), lines, strict=True):
                gem, a, b, reverse = row
                fields = line.split()
                self.assertEqual(
                    list(map(int, fields[26:28])), [b, a] if reverse else [a, b]
                )
                actual = [
                    float(v) - x for v, x in zip(fields[:4], baseline, strict=True)
                ]
                j = amethyst.GEMS.index(gem)
                change = ((0, 0, 0, 0), (0, -7, 1, 0), (7, -7, 0, 0), (0, -7, 0, 7))[j]
                self.assertEqual(actual, [count * x for x in change])

                # Capture the actual profile passed to SimC without a simulator.
                class Captured(Exception):
                    pass

                with patch.object(batch, "reference", side_effect=Captured) as ref:
                    with self.assertRaises(Captured):
                        batch.sample(
                            batch.ROWS.index(row[1:]),
                            10,
                            1,
                            gem=gem,
                            **({"full": True} if profile == "MID1" else {})
                        )
                    args = ref.call_args.kwargs["extra"]
                self.assertEqual(sum(s.count(str(gem)) for s in args), count)
                for s in amethyst.sockets(profile):
                    self.assertIn(amethyst.replace(s, gem), args)
                for slot, v in zip(
                    ("main_hand", "off_hand"), fields[26:28], strict=True
                ):
                    self.assertTrue(
                        any(
                            s.startswith(slot + "=") and s.endswith(",enchant_id=" + v)
                            for s in args
                        )
                    )

    def test_reject_other_colors(self):
        with self.assertRaises(ValueError):
            amethyst.replace("waist=x,gem_id=240900", 240908)
        self.assertEqual(
            amethyst.replace(
                "head=x,id=240900,gem_id=240900/240892,enchant_id=240900", 240898
            ),
            "head=x,id=240900,gem_id=240898/240892,enchant_id=240900",
        )

    def test_approaches_use_the_same_clock(self):
        import approach

        self.assertEqual(
            approach.rust(), ["--phases", "tests/approach.txt", "--approach", "24"]
        )
        self.assertEqual(
            approach.simc(), "raid_events+=/movement,first=10,cooldown=10,distance=24"
        )
        # Same overall duration but a shifted first movement.
        shifted = (
            approach.SCHEDULE.read_text()
            .replace("10000 ", "10001 ", 1)
            .replace("6000 ", "5999 ", 1)
        )
        with patch.object(approach, "SCHEDULE") as path:
            path.read_text.return_value = shifted
            with self.assertRaises(ValueError):
                approach.rust()

    def test_scenario_identity(self):
        for profile in g.PROFILES:
            cases = [
                (m, a, n)
                for m in g.MODES
                for a, n in [(False, 1), (True, 1), (False, 2), (False, 5)]
            ]
            self.assertEqual(len({g.path(profile, *c) for c in cases}), len(cases))
            self.assertEqual(len({g.seed_for(profile, *c) for c in cases}), len(cases))
        for n in (2, 5):
            self.assertIn("--area-probe", g.phase_args(n))
            with self.assertRaises(ValueError):
                g.seed_for("MID1", "hybrid", True, n)
            with patch.object(g.Path, "read_text", return_value="150000 0 1 1"):
                with self.assertRaises(ValueError):
                    g.phase_args(n)
