"""Old labels alone must never authorize loot or change creature identity."""
import json
import unittest

from loot_catalog import HERE, checked_name


class CorrectedNames(unittest.TestCase):
    def test_exact_identity(self):
        for proof in json.loads((HERE/"renamed-drops.json").read_bytes()):
            row={"name":{"en":proof["name"]}}
            match={k:proof[k] for k in ("id","npcId","boss")}
            slug=proof["slug"]
            self.assertEqual(checked_name(row,slug,match,proof),dict(match,evidence=proof["url"]))
            for altered in ("itemName","level","noDrop",match|dict(npcId=-1),
                            match|dict(id=-1),match|dict(boss="Other")):
                with self.assertRaises(ValueError):
                    checked_name(row,slug,altered,proof)
            for diff in (dict(name=proof["previousName"]),dict(slug=slug+"-other"),
                         dict(url=proof["url"]+"-other"),dict(sha256=""),dict(previousName=proof["name"])):
                with self.assertRaises(ValueError):
                    checked_name(row,slug,match,proof|diff)
