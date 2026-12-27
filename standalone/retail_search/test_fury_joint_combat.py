import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from . import fury_joint_combat as combat


class JointCombat(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "m71").mkdir()
        for name in ("actor.simc", "confirm.jsonl"):
            (self.root / "m71" / name).write_text("archive")
        self.receipts = [
            (
                dict(realm=i // 5, parts=[["NECK", i]], commands=[str(i)], cost=5),
                dict(receipt=str(i), levels=[10], gained=[], lost=[]),
            )
            for i in range(35)
        ]

    def compare(self, *, seed=181003, **options):
        def confirm(root, folder, n, workers, rng, *, commands, version):
            self.assertEqual(
                (n, rng, workers, version), (750, 181003, 2, combat.Native.ENCHANTS)
            )
            data = [
                dict(
                    cmd=cmd,
                    dps=80 if cmd else 100,
                    se=1,
                    levels=[10] if cmd else [],
                    n=n,
                    seed=seed,
                )
                for cmd in [[], *commands]
            ]
            (folder / "confirm.jsonl").write_text("\n".join(map(json.dumps, data)))

        output = self.root / "report.csv"
        with (
            patch.object(combat, "purchases", return_value=self.receipts) as purchases,
            patch.object(combat, "digest", return_value=combat.SQUISH_ANSWERS),
            patch.object(combat, "build", return_value=lambda changes: "stats"),
            patch.object(combat, "profile", return_value="control"),
            patch.object(combat, "score", return_value=[100] + [78] * 35) as score,
            patch.object(combat, "confirm", side_effect=confirm),
        ):
            combat.run(self.root, "exe", output, 2, **options)
        purchases.assert_called_once_with(self.root / "m71")
        self.assertEqual(score.call_args.args[3:], (750, 2))
        with output.open() as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 35)
        self.assertEqual(float(rows[0]["gain_error_pp"]), -2)
        return score.call_args, rows[0]

    def test_native_raid_isolated_from_archive(self):
        call, row = self.compare(native_raid=True)
        folder = self.root / "m76/joint"
        self.assertEqual(call.args[1], folder / "actor.simc")
        self.assertTrue((folder / "confirm.jsonl").exists())
        for name in ("actor.simc", "confirm.jsonl"):
            self.assertEqual((self.root / "m71" / name).read_text(), "archive")
        self.assertEqual(
            call.kwargs, dict(bloodlust=True, raid="combined,skyfury", provisions=True)
        )
        self.assertTrue(call.args[2][0].endswith(" 344 344\n"))
        self.assertTrue(call.args[2][1].endswith(" 344 0\n"))
        self.assertEqual(float(row["dps_error_pct"]), -2.5)
        self.assertEqual(float(row["abs_dps_error_pct"]), 2.5)
        self.assertEqual(float(row["abs_dps_error"]), 2)

    def test_default_preserves_m71(self):
        call, row = self.compare()
        self.assertEqual(call.args[1], self.root / "m71/actor.simc")
        self.assertEqual(call.kwargs, dict(bloodlust=True))
        self.assertEqual(call.args[2][0], "stats 344 344 344 331 331\n")
        self.assertFalse((self.root / "m76").exists())
        self.assertEqual(
            list(row),
            "realm slots cost_copper lost gained rust_base simc_base rust_dps simc_dps "
            "se simc_gain_pp gain_error_pp receipt".split(),
        )

    def test_reject_wrong_confirmation_seed(self):
        with self.assertRaisesRegex(ValueError, "unexpected confirmation"):
            self.compare(native_raid=True, seed=1)
