from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from . import tarot


class TarotProof(unittest.TestCase):
    def test_only_the_known_no_delay_row_can_change(self):
        with TemporaryDirectory() as work:
            source, control = Path(work) / "live", Path(work) / "disabled"
            for root in source, control:
                (root / tarot.PATH).parent.mkdir(parents=True)
            line = "{ " + tarot.ROW + " },\n"
            (source / tarot.PATH).write_text(line)
            for candidate in (line, "", line.replace("226221", "     0") + line):
                (control / tarot.PATH).write_text(candidate)
                with self.assertRaises(ValueError):
                    tarot.verify_control(source, control)
            (control / tarot.PATH).write_text(line.replace("226221", "     0"))
            self.assertEqual(
                tarot.verify_control(source, control), control / "engine/simc"
            )
            (source / tarot.PATH).write_text(line.replace("5,    0", "1,    0"))
            with self.assertRaises(ValueError):
                tarot.verify_control(source, control)

    @patch.object(tarot, "check_report", return_value={"dps": 123})
    @patch.object(tarot, "simulate_report")
    def test_equal_average_cannot_mask_an_effect_or_gear_change(self, run, check):
        def report(disabled, *, stats=None, buffs=None, level=17):
            gear = dict(
                id=128978,
                inventory_type=12,
                set_id=0,
                unknown_bonus_count=0,
                gildra_no_item_effects=disabled,
                ilevel=level,
            )
            actor = dict(gear={"trinket1": gear}, stats=stats or [], buffs=buffs or [])
            return {"sim": {"players": [actor]}}

        for changed in (
            report(False),
            report(True, level=18),
            report(True, stats=[{"id": 226221}]),
            report(True, buffs=[{"spell": 226221}]),
            report(True, stats=[{"id": 100}]),
        ):
            run.side_effect = [report(False), changed]
            with self.assertRaises(ValueError):
                tarot.compare(
                    "live", "control", "profile", 72, "trinket1", ",id=128978"
                )
