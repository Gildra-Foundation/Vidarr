"""Re-run the queue audit on re-signed records, altered traces and mutated audit code."""

from copy import deepcopy
import itertools
import json
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from queue_check import audit, describe
import test_report as previous

HERE = Path(__file__).resolve().parent


class TestQueue(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frozen = json.loads((HERE / "frozen.json").read_bytes())
        cls.denied = json.loads((HERE / "rejected.json").read_bytes())
        summary, intervals, logs, carts, initial = audit(HERE / "runs", cls.frozen, cls.denied)
        if (len(summary), len(intervals), len(logs), len(carts), len(initial)) != (
            4,
            48,
            9,
            123,
            48,
        ):
            raise AssertionError("baseline inventory")

    def test_orders(self):
        names = ("crit", "haste", "mastery", "vers")
        case = dict(profile="probe", kit="example", race="maghar_orc")
        for r in itertools.product(range(4), repeat=4):
            (row,) = describe(case, [((0, 0, 0), (0, 0, *r))])
            second = sorted(r)[2]
            eligible = sorted(n for n, rating in zip(names, r) if rating >= second)
            self.assertEqual(row["pair"], "+".join(eligible) if len(eligible) == 2 else "ambiguous")
        print("PASS 256 rating orders")

    def test_previous_faults(self):
        def check(folder):
            return audit(folder, self.frozen, self.denied)[:3]

        with patch.object(previous, "__file__", __file__), patch.object(previous, "audit", check):
            previous.Reporting("test_tampering").test_tampering()

    def test_freeze(self):
        for fault in (
            "decisions",
            "duplicate_offer",
            "quantity",
            "price",
            "slot",
            "rejected_profile",
            "cutoff",
            "prior_predictions",
            "refusal_reason",
            "refused_index",
            "partial_success",
        ):
            with self.subTest(fault=fault):
                frozen, denied = deepcopy((self.frozen, self.denied))
                first = frozen[0]["trace"]["offers"]
                if fault == "decisions":
                    frozen[0]["trace"]["decisions"] = "0" * 64
                if fault == "duplicate_offer":
                    first[1] = first[0]
                if fault == "quantity":
                    first[0][3] = 0
                if fault == "price":
                    first[0][2] += 1
                if fault == "slot":
                    first[0][4] = 0
                if fault == "rejected_profile":
                    denied["case"]["sha256"] = frozen[-1]["profile_sha256"]
                if fault == "cutoff":
                    for trace in [frozen[2]["trace"], denied["trace"]]:
                        (offer,) = [r for r in trace["offers"] if r[0] == 1860761620]
                        offer[-1]["stats"][-1] += 1
                if fault == "prior_predictions":
                    frozen[0]["frozen"]["predictions"].reverse()
                if fault == "refused_index":
                    denied["runs"]["plate"]["error"] = denied["runs"]["control"]["error"]
                if fault == "refusal_reason":
                    denied["runs"]["plate"]["error"] = "unrelated error"
                if fault == "partial_success":
                    denied["runs"]["control"]["complete"] = True
                with self.assertRaises(ValueError):
                    audit(HERE / "runs", frozen, denied)
                print("REJECTED", fault)

    def test_mutations(self):
        source = (HERE / "queue_check.py").read_text()
        with TemporaryDirectory() as work:
            target = Path(work) / "queue_check.py"
            for name, old, new in (
                ("baseline", None, None),
                ("ignore budget", "p + q > int(replay.BUDGET)", "False"),
                ("prefer expensive duplicates", "min(candidate,", "max(candidate,"),
                ("omit chest", "t - x - y + i + j", "t - x + i"),
                ("wrong cutoff", "ratings[b] - ratings[c]", "ratings[a] - ratings[b]"),
                ("change prior groups", "seed=seed, groups=n", "seed=seed, groups=n+1"),
            ):
                if old:
                    self.assertEqual(source.count(old), 1)
                target.write_text(source if not old else source.replace(old, new))
                mutant = runpy.run_path(str(target))
                args = (HERE / "runs", self.frozen, self.denied)
                if old:
                    with self.assertRaises(ValueError):
                        mutant["audit"](*args)
                    print("KILLED", name)
                else:
                    mutant["audit"](*args)
                    print("PASS original audit")


if __name__ == "__main__":
    unittest.main()
