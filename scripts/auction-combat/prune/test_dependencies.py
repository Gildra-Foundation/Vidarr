import unittest
from dependencies import closure, inactive


class Stats(unittest.TestCase):
    def test_graph(self):
        graph = {"dps": ["proc"], "proc": ["cap", "agi"], "cap": ["agi", "dps"], "agi": []}
        self.assertEqual(closure(graph, ["dps"]), set(graph))
        self.assertIsNone(closure(graph, ["unknown"]))
        del graph["agi"]
        self.assertIsNone(closure(graph, ["dps"]))

    def test_context(self):
        self.assertEqual(inactive("ClassDruid", True), set())
        self.assertEqual(inactive("ClassWarrior", False), set())
        self.assertEqual(inactive("unknown", True), set())
        self.assertEqual(inactive("ClassWarrior", True), {16})

    def test_consumers_and_unknowns(self):
        from dependencies import drop, count
        self.assertEqual(drop([3, 5, 6], {1}), (3, 0, 6))
        with self.assertRaises(ValueError):
            drop([1, 2], {-1})
        self.assertEqual(count({"x": [[1, 2], [1, 2], [1, 3]]}), (2, 4, 1))
