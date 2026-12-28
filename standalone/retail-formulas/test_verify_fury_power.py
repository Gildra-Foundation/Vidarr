"""Reconstruct the native talent export and check artificial aggregate reports."""

import json
import unittest

import verify_fury_blast as blast
import verify_fury_power as power
import verify_fury_rotation as base
from test_verify_fury_blast import fixture as ordinary


def with_power():
    # M70 player.cpp::generate_traits_hash writes warrior nodes by ID.
    # Read the baseline export through the target node and purchase one
    # full, non-choice rank there. Its suffix, including choices, is intact.
    trees = [
        t
        for t in map(
            json.loads, (base.ROOT / "data/talents.jsonl").read_text().splitlines()
        )
        if {71, 72, 73}.intersection(t["specs"]) and t["tree"] in (1, 2, 3, 4)
    ]
    (entry,) = [t for t in trees if t["entry"] == 117404]
    base.check(entry, tree=3, kind=0, hero=61, spell=437118, ranks=1, granted=[])
    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
    bits = "".join(f"{alphabet.index(c):06b}"[::-1] for c in blast.TALENTS[1, 1])
    i = 8 + 16 + 128
    for node in sorted({t["node"] for t in trees}):
        if node == entry["node"]:
            if bits[i] != "0":
                raise ValueError("Burst of Power already selected")
            bits = bits[:i] + "1100" + bits[i + 1 :]
            return "".join(
                alphabet[int(bits[j : j + 6][::-1], 2)] for j in range(0, len(bits), 6)
            )
        if bits[i] == "0":
            i += 1
        elif bits[i + 1] == "0":
            i += 2
        else:
            i += 3 + 6 * int(bits[i + 2])  # partial rank
            i += 1 + 2 * int(bits[i])  # choice index


def fixture(profile, control):
    report = ordinary(profile, control)
    if control.burst_of_power:
        player = report["sim"]["players"][0]
        player["buffs"].append(
            dict(
                name="burst_of_power",
                spell=437121,
                start_count=8,
                refresh_count=3,
                overflow_stacks=3,
                overflow_total=5,
                expire_count=1,
                uptime=4,
            )
        )
        # 22 grants - 5 waste - 1 expired - 1 clipped = 15 consumptions.
        # The warmup contributes one further consumption versus this mean.
        count = 15 + 1 / (power.ITERATIONS + 1)
        player["gains"].append(
            dict(
                name="burst_of_power",
                rage=dict(count=count, actual=2 * count - 1, overflow=1),
            )
        )
    return report


class PowerReference(unittest.TestCase):
    def test_native_talent_and_exact_actor_difference(self):
        self.assertEqual(with_power(), power.TALENTS[1])
        for h in blast.HEALTH:
            ordinary_actor = blast.actor("high", "thane", blast.Control(h, 1, 1))
            for branch, active in power.MODES:
                ctl = power.Control(h, active)
                text = power.actor("high", branch, ctl)
                self.assertEqual(
                    text,
                    ordinary_actor.replace(
                        "117394:1", "117394:1" + "/117404:1" * active
                    ),
                )
                for entry in (112259, 112255):
                    self.assertIn(f"{entry}:1", text)
        for branch, active in (("thane", 2), ("slayer", 1)):
            with self.assertRaises(ValueError):
                power.actor("low", branch, power.Control(15, active))

    def test_overflow_clipping_and_warmup(self):
        ctl = power.Control(15, 1)
        report = fixture("low", ctl)
        row = power.reference(report, "low", "thane", ctl)
        values = {
            k.removeprefix("simc_power_"): v * power.SECONDS
            for k, v in row.items()
            if k.startswith("simc_power_")
        }
        self.assertAlmostEqual(values["procs_per_s"], 11)
        self.assertAlmostEqual(values["wasted_per_s"], 5)
        self.assertAlmostEqual(values["expired_lower_per_s"], 1)
        self.assertAlmostEqual(values["expired_upper_per_s"], 2)
        self.assertAlmostEqual(values["consumed_lower_per_s"], 13)
        self.assertAlmostEqual(
            values["consumed_upper_per_s"], 15 + 16 / power.ITERATIONS
        )
        self.assertAlmostEqual(
            values["rage_per_s_with_warmup"], 30 + 2 / (power.ITERATIONS + 1)
        )
        player = report["sim"]["players"][0]
        player["gains"][-1]["rage"]["overflow"] = 0
        with self.assertRaisesRegex(ValueError, "rage"):
            power.reference(report, "low", "thane", ctl)
        player["gains"][-1]["rage"] = dict(actual=12, overflow=0, count=6)
        with self.assertRaisesRegex(ValueError, "stack accounting"):
            power.reference(report, "low", "thane", ctl)


if __name__ == "__main__":
    unittest.main()
