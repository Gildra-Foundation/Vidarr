import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import measure_fury_rank_catalog as bench


class Catalog(unittest.TestCase):
    def test_schedule_and_digests_are_bound_to_actual_output(self):
        def sample(command):
            exe, workers, *rest = command
            hero = exe.name.split("_")[1]
            self.assertEqual(rest, ["1024"] if hero == "thane" else [])
            return hero.encode(), dict(
                zip(bench.PARAMS, [8 / int(workers), 6, 1, 8192])
            )

        with TemporaryDirectory() as work, patch.object(bench, "REPORT", Path(work)):
            for hero, (name, _) in bench.CASES.items():
                dest = Path(work) / name
                dest.mkdir()
                (dest / "catalog.tsv").write_text(hero)
            out = Path(work) / "measure.csv"
            with patch.object(bench, "measure", side_effect=sample) as measured:
                bench.run(Path(work), out)
                self.assertEqual(measured.call_count, 8)
            with patch.object(
                bench, "measure", side_effect=AssertionError
            ), redirect_stdout(StringIO()) as stdout:
                bench.check(out)
                self.assertIn("1/4 wall ratio 4.0", stdout.getvalue())
            good = out.read_text()
            for bad in [
                good.replace("thane", "slayer", 1),
                good.replace("2.0", "inf", 1),
                good.rsplit("\n", 2)[0],
            ]:
                out.write_text(bad)
                with self.assertRaises(ValueError):
                    bench.check(out)
            out.write_text(good)
            (Path(work) / "thane-catalog" / "catalog.tsv").write_text("changed")
            with self.assertRaises(ValueError):
                bench.check(out)
            with patch.object(bench, "measure", side_effect=sample), self.assertRaises(
                ValueError
            ):
                bench.run(Path(work), Path(work) / "wrong.csv")
