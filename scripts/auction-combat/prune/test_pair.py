import unittest
from pair import group


class Pair(unittest.TestCase):
    def test_only_audited_necks(self):
        def row(**updates):
            gear = [{}, dict(id=12034, randomSuffix=12725, **updates)]
            return {"raid": {"parties": [{"players": [{"equipment": {"items": gear}}]}]}}
        a = row()
        b = row()
        b["raid"]["parties"][0]["players"][0]["equipment"]["items"][1]["id"] = 12025
        self.assertEqual(group(a), group(b))
        self.assertNotEqual(a, b)
        self.assertNotEqual(group(a), group(row(enchant=3)))
        self.assertNotEqual(group(a), group(dict(b, encounter={"targets": []})))
        self.assertNotEqual(group(a), group(dict(b, simOptions={"randomSeed": "5"})))
        b["raid"]["parties"][0]["players"][0]["equipment"]["items"][1]["randomSuffix"] += 1
        self.assertNotEqual(group(a), group(b))
