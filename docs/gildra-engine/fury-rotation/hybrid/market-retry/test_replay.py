"""Ensure internal checks reject recomputed digests on inconsistent outputs."""

from contextlib import redirect_stdout
import csv
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from verify import analyze, result
from replay import HERE


class Replay(unittest.TestCase):
    def test_control_cannot_drop_an_outsider_or_change_the_cart(self):
        for edit in [
            lambda row: row["control"]["ranking"].pop(),
            lambda row: row["control"].update(seed=921753),
            lambda row: row["control"]["ranking"][0].update(price=0),
            lambda row: row["control"]["ranking"][0].update(lots=[1, 2]),
            lambda row: row["frozen"]["predictions"].reverse(),
            lambda row: row["actor"].update(level=81),
        ]:
            with self.subTest(
                line=edit.__code__.co_firstlineno
            ), tempfile.TemporaryDirectory() as work, redirect_stdout(StringIO()):
                root = Path(work) / "runs"
                shutil.copytree(HERE / "runs", root)
                path = root / "equipped-control"
                file = path / "control-11.json"
                rows = json.loads(file.read_bytes())
                edit(rows[2])
                file.write_text(json.dumps(rows))
                with (path / "time.csv").open() as f:
                    (clock,) = csv.DictReader(f)
                clock["digest"] = sha256(file.read_bytes()).hexdigest()
                with (path / "time.csv").open("w") as f:
                    writer = csv.DictWriter(f, fieldnames=clock)
                    writer.writeheader()
                    writer.writerow(clock)
                result(path, "11", "control")
                with self.assertRaises(ValueError):
                    analyze(root, StringIO())


if __name__ == "__main__":
    unittest.main()
