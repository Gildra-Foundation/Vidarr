from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from .fury90_cold import run
from .fury90_cold_report import verify


class ColdReplay(unittest.TestCase):
    def test_existing_directory_never_reused(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            with self.assertRaises(FileExistsError):
                run(root, root, None, 6)
            with self.assertRaises(ValueError):
                run(root, root / "new", None, 1)
            self.assertFalse((root / "new").exists())

    def test_rebuild_probe_and_procure_before_auditing(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            binary = root / "m70/simc/engine/simc"
            binary.parent.mkdir(parents=True)
            binary.touch()
            fresh = root / "new"

            def picker(folder, out, exe, workers, bare, balance):
                self.assertEqual(folder, fresh)
                self.assertIsNone(bare)
                self.assertTrue(balance)
                out.mkdir()
                (out / "offers.jsonl").write_text("wrong market")

            with patch("retail_search.fury90_cold.node", autospec=True) as node, patch(
                "retail_search.fury90_cold.gems", autospec=True
            ) as gems, patch(
                "retail_search.fury90_cold.probe", autospec=True
            ) as probe, patch(
                "retail_search.fury90_cold.join", autospec=True
            ) as join, patch(
                "retail_search.fury90_cold.pick", side_effect=picker
            ):
                with self.assertRaisesRegex(ValueError, "market"):
                    run(root, fresh, Path("exe"), 6)
                probe.assert_called_once_with(fresh, fresh / "m82/market", 5)
                gems.assert_called_once_with(fresh, fresh / "gem-coverage.csv")
                join.assert_called_once_with(root, fresh / "m82/market")
                self.assertEqual(len(node.call_args_list), 2)
                self.assertFalse((fresh / "cold.json").exists())
            with self.assertRaisesRegex(ValueError, "unexpected market"):
                verify(fresh, root, "balanced")
