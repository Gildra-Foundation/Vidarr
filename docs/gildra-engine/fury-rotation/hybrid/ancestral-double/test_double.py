import unittest

from check_double import HERE, read, replay, verify


class Double(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.market = replay.market()

    def test_control(self):
        report, pairs = verify(*read(HERE / "raw"), self.market)
        self.assertEqual((report["control_leader"], report["challenger"]), (28, 29))
        self.assertEqual((report["unresolved"], report["outside_contenders"]), (1, 0))
        self.assertLess(abs(report["delta_dps"]), report["se_dps"])
        self.assertEqual(len(pairs), 6)

    def test_corruption(self):
        for label, change in (
            ("freeze", lambda a, p, c: a["frozen"]["predictions"].reverse()),
            ("missing offer", lambda a, p, c: a["trace"]["offers"].pop()),
            ("price", lambda a, p, c: c["control"]["ranking"][0].update(price=1)),
            ("missing outsider", lambda a, p, c: c["control"]["ranking"].pop()),
            ("shared seed", lambda a, p, c: c["frozen"].update(seed=p["frozen"]["seed"])),
            ("forced winner", lambda a, p, c: p["summary"].update(unresolved=False)),
        ):
            with self.subTest(label=label):
                data = read(HERE / "raw")
                change(*data)
                with self.assertRaises(ValueError):
                    verify(*data, self.market)


if __name__ == "__main__":
    unittest.main()
