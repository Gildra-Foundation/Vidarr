from random import Random
from unittest import TestCase
from .fury90_basket_rank import leaders


class TopVectors(TestCase):
    def test_exact_costs_and_distinct_scores_against_cartesian_search(self):
        r = Random(81)
        for _ in range(50):

            def variant(i):
                return (r.randrange(10), *(r.randrange(3) for _ in range(5)), i)

            a, b = [variant(i) for i in range(30)], [variant(i) for i in range(10)]
            weights = tuple(r.randint(-1, 2) for _ in range(5))
            budget = r.randint(0, 20)
            k = r.randint(1, 10)
            options = {}
            for price, *gem, g in a:
                for cost, *scroll, e in b:
                    vector = tuple(x + y for x, y in zip(gem, scroll))
                    if price + cost <= budget:
                        score = sum(x * y for x, y in zip(weights, vector))
                        rank = (-score, price + cost, vector, g, e)
                        options[vector] = min(options.get(vector, rank), rank)
            self.assertEqual(
                leaders(a, b, weights, budget, k), sorted(options.values())[:k]
            )

    def test_equal_stats_from_different_hosts_keep_cheapest_pair(self):
        a = [(8, 3, 0, 0, 0, 0, 1), (2, 2, 0, 0, 0, 0, 2)]
        b = [(0, 0, 0, 0, 0, 0, 3), (1, 1, 0, 0, 0, 0, 4)]
        self.assertEqual(
            leaders(a, b, (1, 0, 0, 0, 0), 8, 1), [(-3, 3, (3, 0, 0, 0, 0), 2, 4)]
        )
