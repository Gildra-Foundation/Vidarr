import copy
import unittest
from calibrate_replay import project, schedule


class Calibration(unittest.TestCase):
    def setUp(self):
        self.base = dict(raid=dict(parties=[dict(players=[{"class": "ClassWarrior"}])]),
                         simOptions=dict(iterations=48, randomSeed="12"))

    def change(self, idx):
        req = copy.deepcopy(self.base)
        v = [0]*39
        v[idx] = 4
        req["raid"]["parties"][0]["players"][0]["bonusStats"] = {"stats": v}
        return req

    def test_exact_key(self):
        probe = self.change(16)
        self.assertEqual(project(probe), project(self.base))
        self.assertNotEqual(probe, self.base)
        for i in range(39):
            if i != 16:
                self.assertNotEqual(project(self.change(i)), project(self.base))
        for change in (dict(encounter={"targets": []}), dict(simOptions={"randomSeed": "13"}),
                       dict(simOptions={"iterations": 32}), dict(engine="candidate")):
            self.assertNotEqual(project(dict(probe, **change)), project(self.base))
        for kind in ("ClassDruid", "Unknown"):
            self.base["raid"]["parties"][0]["players"][0]["class"] = kind
            self.assertNotEqual(project(self.change(16)), project(self.base))

    def test_physical(self):
        rows = [self.base, self.change(16), self.change(1)]
        keep, mapping = schedule(rows, True)
        self.assertEqual(keep, [0, 2])
        self.assertEqual(mapping, [0, 0, 1])
