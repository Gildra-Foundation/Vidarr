"""Inject faults in copies of the saved records and of the verifier itself."""

from hashlib import sha256
import csv
import itertools
import json
from pathlib import Path
import runpy
from shutil import copyfile, copytree
from tempfile import TemporaryDirectory
import unittest

from verify import HERE, check


class Resolution(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        summary, pairs, logs = check(HERE)
        if (summary["unique"], len(pairs), len(logs)) != (30, 12, 9):
            raise AssertionError("baseline")

    def test_rank_projection(self):
        with (HERE.parent / "ancestral-ties/orders.csv").open() as f:
            table = {
                tuple(int(row[k]) for k in "CHMV"): row["first_two"] for row in csv.DictReader(f)
            }
        self.assertEqual(len(table), 256)
        for ratings in itertools.product(range(4), repeat=4):
            rank = tuple(sorted(set(ratings)).index(v) for v in ratings)
            self.assertEqual(table[ratings], table[rank])
        print("PASS 256 rating projections")

    def test_records(self):
        for fault in (
            "old_prior",
            "old_digest",
            "original_digest",
            "profile",
            "frozen",
            "trace",
            "price",
            "dropped_tie",
            "wall",
            "rss",
        ):
            with self.subTest(fault=fault), TemporaryDirectory() as work:
                tmp = Path(work)
                copytree(HERE / "runs", tmp / "runs")
                copyfile(HERE / "original.jsonl", tmp / "original.jsonl")
                frozen = json.loads((HERE / "frozen.json").read_bytes())
                previous = [
                    json.loads(line) for line in (HERE / "previous.jsonl").read_text().splitlines()
                ]
                logs = [
                    json.loads(line) for line in (tmp / "runs/runs.jsonl").read_text().splitlines()
                ]
                if fault == "old_prior":
                    frozen[0]["frozen"]["predictions"].reverse()
                if fault == "original_digest":
                    (tmp / "original.jsonl").write_bytes((HERE / "previous.jsonl").read_bytes())
                if fault == "old_digest":
                    previous[1]["digest"] = "0" * 64
                if fault == "profile":
                    frozen[-1]["profile_sha256"] = frozen[-2]["profile_sha256"]
                if fault == "frozen":
                    frozen[-1]["frozen"]["predictions"].reverse()
                if fault == "trace":
                    frozen[-1]["trace"]["offers"].pop()
                if fault == "wall":
                    logs[0]["wall_s"] = "nan"
                if fault == "rss":
                    logs[-1]["max_rss_kib"] = 192 * 1024 + 1
                if fault in ("price", "dropped_tie"):
                    path = tmp / "runs/control.json"
                    data = json.loads(path.read_bytes())
                    ranking = data[0]["control"]["ranking"]
                    (tie,) = [r for r in ranking if r["lots"] == [1860761620, 0]]
                    if fault == "price":
                        tie["price"] -= 1
                    else:
                        ranking.remove(tie)
                    path.write_text(json.dumps(data))
                    logs[1]["digest"] = sha256(path.read_bytes()).hexdigest()
                (tmp / "frozen.json").write_text(json.dumps(frozen))
                (tmp / "runs/runs.jsonl").write_text("\n".join(map(json.dumps, logs)))
                (tmp / "previous.jsonl").write_text("\n".join(map(json.dumps, previous)))
                with self.assertRaises(ValueError):
                    check(tmp)
                print("REJECTED", fault)

    def test_mutations(self):
        source = (HERE / "verify.py").read_text()
        with TemporaryDirectory() as work:
            target = Path(work) / "verify.py"
            for name, old, new in (
                ("baseline", None, None),
                ("prefer versatility", '== "CM"', '== "CV"'),
                ("omit last cart", "in by_price]", "in by_price[:-1]]"),
                ("reuse verification seed", "seed=seed, groups=n", "seed=1, groups=n"),
                ("mix previous profile", "current = rows[-1]", "current = rows[-2]"),
            ):
                if old:
                    self.assertEqual(source.count(old), 1)
                target.write_text(source if not old else source.replace(old, new))
                variant = runpy.run_path(str(target))
                if old:
                    with self.assertRaises(ValueError):
                        variant["check"](HERE)
                    print("KILLED", name)
                else:
                    variant["check"](HERE)
                    print("PASS original verifier")


if __name__ == "__main__":
    unittest.main()
