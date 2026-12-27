from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import json

from .fury90_basket_rank import response
from .fury90_expected import evaluate
from .fury90_picker import predict
from .fury90_outfits import Outfit
from .test_fury90_picker import pick


class Expected(TestCase):
    @patch("retail_search.fury90_expected.subprocess.run")
    def test_require_exact_results(self, proc):
        for value in ("0", "inf", "nan", "2\n3", ""):
            proc.return_value.stdout = value
            with self.assertRaises(ValueError):
                evaluate("exe", "actor", ["base\n"])
        with self.assertRaises(ValueError):
            evaluate("exe", "actor", ["base\nextra\n"])
        proc.return_value.stdout = "12.25\n13\n"
        self.assertEqual(evaluate("exe", "actor", ["base\n", "add\n"]), [12.25, 13.0])

    @patch("retail_search.fury90_basket_rank.score", side_effect=AssertionError)
    @patch("retail_search.fury90_picker.score", side_effect=AssertionError)
    @patch("retail_search.fury90_expected.evaluate")
    @patch("retail_search.fury90_picker.screen")
    def test_no_rust_fights_for_planning_or_ranking(self, native, formula, *_):
        unsupported = Outfit((pick("HEAD", 1),), ())
        with TemporaryDirectory() as d:
            root = Path(d)
            formula.return_value = [100, *([132, 164, 196] * 5)]
            self.assertEqual(
                [x["milli_dps"] for x in response(root, "exe", 1, expected=True)],
                [1000] * 5,
            )
            native.assert_not_called()
            native.return_value = {
                (): dict(base=200, dps=200),
                unsupported.commands: dict(base=200, dps=150, levels=[100]),
            }
            formula.return_value = [100]
            jobs = {unsupported.commands: unsupported}
            values = predict(root, root / "first", jobs, "exe", 1, 10, expected=True)
            self.assertEqual(native.call_args.args[2], jobs)
            self.assertEqual(values, {unsupported.commands: 0.75})
            self.assertEqual(
                json.loads((root / "first/rust.jsonl").read_bytes())["n"], 0
            )
