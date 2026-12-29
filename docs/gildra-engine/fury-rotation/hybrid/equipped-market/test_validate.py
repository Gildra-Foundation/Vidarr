"""Alter the receipt without changing the predicted winner."""

from copy import deepcopy
import json
import unittest

from validate import HERE, owned


class Receipt(unittest.TestCase):
    def test_receipt_is_bound_to_physical_variant_and_wearer(self):
        for i, row in enumerate(json.loads((HERE / "runs/plate-11.json").read_bytes())):
            actor = row["actor"]
            owned(actor, i)
            with self.assertRaises(ValueError):
                owned(actor, (i + 1) % 3)
            for edit in [
                lambda a, v: a.update(consumes_market_stock=True),
                lambda a, v: a["owned_variants"].pop(),
                lambda a, v: v.update(region="eu"),
                lambda a, v: v.update(digest="0" * 64),
                lambda a, v: v["key"].update(lot=1),
                lambda a, v: v["item"]["bonus_lists"].reverse(),
                lambda a, v: v["item"]["modifiers"].pop(),
                lambda a, v: v["item"].update(context=1),
                lambda a, v: v["plain"].update(level=1),
                lambda a, v: v["plain"]["stats"].reverse(),
            ]:
                for slot in (0, 1):
                    with self.subTest(
                        wearer=i, slot=slot, line=edit.__code__.co_firstlineno
                    ):
                        changed = deepcopy(actor)
                        edit(changed, changed["owned_variants"][slot])
                        with self.assertRaises(ValueError):
                            owned(changed, i)


if __name__ == "__main__":
    unittest.main()
