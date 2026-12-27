from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase

from .fury90_projection import project
from .test_fury90_picker import pick


class Catalogs(TestCase):
    def test_dominated_bare_pair_kept_for_different_upgrade_rules(self):
        with TemporaryDirectory() as d:
            exe = Path(d) / "pairs"
            subprocess.run(
                [
                    "rustc",
                    "--edition=2021",
                    Path(__file__).with_name("gear_pairs.rs"),
                    "-o",
                    exe,
                ],
                check=True,
            )
            base = [
                dict(pick(s, i).equip, slotType=s)
                for i, s in enumerate(("NECK", "FINGER_1"), 20)
            ]
            a, b, c = pick("NECK", 1, 5), pick("FINGER_1", 2, 3), pick("FINGER_1", 3, 6)
            values = {a.command: 10, b.command: 25, c.command: 20}

            def front(tag):
                ((row, _, options),) = project(exe, base, [a, b, c], values, 0, tag)
                self.assertEqual(row["affordable"], 2)
                return {v.picks[1].key for v in options}

            self.assertEqual(front(None), {b.key})
            self.assertEqual(front(lambda p: int(p is c)), {b.key, c.key})
