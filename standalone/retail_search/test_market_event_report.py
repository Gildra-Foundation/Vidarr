from unittest import TestCase
from .market_event_report import check


class EventReport(TestCase):
    def test_expired_boundary_and_unknown(self):
        self.assertEqual(
            check([92711, 100956], "1 1 1.6 0 0 0 100956", {92711}, 2), ({92711}, True)
        )
        for bad in ["1 1 1.6 0 0 0 92711", "1 0 1.6 0 0 0", "1 1 1 0 0 0 100956"]:
            with self.assertRaises(ValueError):
                check([92711, 100956], bad, {92711}, 2)

    def test_each_tick_and_known_trigger(self):
        self.assertEqual(
            check([61257, 31829], "2 0 1 0 1 15", {61257, 31829}, 2),
            ({61257, 31829}, False),
        )
        with self.assertRaises(ValueError):
            check([61257], "1 0 1 0 0 12", {61257}, 1)
