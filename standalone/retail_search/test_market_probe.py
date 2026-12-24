from collections import Counter
import itertools
import unittest

from .market_probe import gear, load_rings, quote


class RingMarket(unittest.TestCase):
    def test_exact_slot(self):
        profile = (
            "finger1=band,id=1,gem_id=240900/240892,enchant_id=7967\n"
            "finger2=ring,id=2,gem_id=240892,bonus_id=1/2\n"
        )
        rings = load_rings(profile)
        self.assertEqual(
            gear(rings, [240890, 240892]),
            dict(
                finger1="band,id=1,gem_id=240890/240892,enchant_id=7967",
                finger2="ring,id=2,gem_id=240892,bonus_id=1/2",
            ),
        )
        with self.assertRaises(ValueError):
            load_rings(profile.replace("gem_id=240900", "gem_id="))
        with self.assertRaises(ValueError):
            load_rings(profile + profile)

    def test_rust_against_independent_enumeration(self):
        ids = [240890, 240892, 240900]
        installed = list(itertools.product(ids + [240908], repeat=2))
        costs = {ids[0]: [30, 50], ids[1]: [40], ids[2]: [70, 70]}
        rows = [
            dict(item=dict(id=k), quantity=1, unit_price=price)
            for k, prices in costs.items()
            for price in prices
        ]
        for i, row in enumerate(reversed(rows), 1):
            row["id"] = i
        budget = 100
        results = quote(
            dict(
                installed=installed,
                allowed=ids,
                budgetCopper=budget,
                market=dict(auctions=rows[::-1]),
            )
        )
        for owned, result in zip(installed, results, strict=True):
            expected = {}
            rejected = dict(insufficient=0, overBudget=0)
            for pair in itertools.product(*[set(ids + [k]) for k in owned]):
                demand = Counter(g for g, old in zip(pair, owned) if g != old)
                if any(len(costs[g]) < n for g, n in demand.items()):
                    rejected["insufficient"] += 1
                    continue
                total = sum(sum(costs[g][:n]) for g, n in demand.items())
                if total > budget:
                    rejected["overBudget"] += 1
                    continue
                expected[pair] = total
            candidates = result["candidates"]
            self.assertEqual(tuple(candidates[0]["pair"]), owned)
            self.assertEqual(result["excluded"], rejected)
            self.assertEqual(len(candidates), len(expected))
            self.assertEqual(
                {
                    tuple(row["pair"]): row["result"]["totalCopper"]
                    for row in candidates
                },
                expected,
            )
