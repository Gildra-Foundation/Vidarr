import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from . import legacy_effect as audit


class LegacyEffectTest(unittest.TestCase):
    def test_control_only_changes_targeted_type_five(self):
        row = "  {  31809, 226221, 123891,   0,   5,    0,      -1,      -1 },\n"
        other = row.replace("123891", "123892")
        self.assertEqual(
            audit.remove_records(row + other, {123891}),
            row.replace("226221", "     0") + other,
        )
        for bad in (other, row + row, row.replace(" 5,", " 2,")):
            with self.assertRaises(ValueError):
                audit.remove_records(bad, {123891})

    def test_report_rechecks_build_and_rejects_silent_dps_drift(self):
        builds = ["a", "b"]
        case = {"spec": "fury"}
        proof = audit.fingerprint(builds, case)
        record = dict(
            proof=proof, builds=builds, case=case, live=100, control=100, differences=[]
        )
        with TemporaryDirectory() as d:
            root = Path(d)
            target = root / "report.csv"
            with self.assertRaises(FileNotFoundError):
                audit.report(root, builds, [case], target, False)
            self.assertFalse(target.exists())
            path = root / (proof + ".json")
            path.write_text(json.dumps(record))
            self.assertEqual(audit.verified(path, builds, case), record)
            for change in (
                dict(builds=builds[::-1]),
                dict(control=99),
                dict(live=float("nan")),
                dict(differences=["extra"]),
            ):
                path.write_text(json.dumps(record | change))
                with self.assertRaises(ValueError):
                    audit.verified(path, builds, case)

    def test_conflicting_regional_plans_cannot_share_a_result(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            folder = root / "fury"
            folder.mkdir()
            for name in ("character", "specializations", "equipment"):
                (folder / (name + ".json")).write_text("{}")
            (folder / "armory.simc").write_text(
                f"local_json={folder}/character.json,spec={folder}/specializations.json,equipment={folder}/equipment.json"
            )
            plans = {
                s: {"same": [f"head=,id=1,bonus_id={i}"]}
                for i, s in enumerate(("eu", "us"))
            }
            (folder / "plans.json").write_text(json.dumps(dict(args=[], plans=plans)))
            with self.assertRaisesRegex(ValueError, "variant collision"):
                audit.cases(
                    root,
                    [
                        dict(spec="fury", key="same", itemId=1, snapshot=s)
                        for s in plans
                    ],
                )
