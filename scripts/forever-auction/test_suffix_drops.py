import unittest

from auctions import Buyouts, Lot
from loot_sources import add_drops, choices, conditional_drops, locations
from market_jobs import validate
from variants import Variant


class ConditionalLoot(unittest.TestCase):
    def test_only_exact_variants_of_selected_bosses_are_free(self):
        book=Buyouts([])
        row=conditional_drops()["gnomeregan"][0]
        self.assertEqual((row["npcId"],row["id"]),(7800,9461))
        base=Variant(9461)
        variant=Variant(9461,row["suffixes"][0])
        book.by_item[variant]=[Lot(123,50,1)]
        add_drops(book,["gnomeregan"])
        self.assertEqual(book.quote(variant,1),(50,(123,)))
        add_drops(book,["gnomeregan"],random_properties=True)
        self.assertEqual(book.quote(variant,1),(0,()))
        self.assertNotIn(base,book.drops)
        self.assertNotIn(Variant(9461,1),book.drops)
        self.assertEqual({v.suffix for v in book.drops if v.base==9461},set(row["suffixes"]))
        self.assertEqual(book.drops[variant][0]["randomSuffix"],variant.suffix)
        add_drops(book,["dire-maul"],random_properties=True)
        self.assertEqual(book.quote(variant,1),(50,(123,)))

    def test_never_mix_modes_or_assume_a_string_is_opt_in(self):
        for body in [dict(randomProperties=True),dict(source="loot",locations=["dire-maul"],randomProperties="true"),
                     dict(source="combined",locations=["gnomeregan"],randomProperties=1)]:
            with self.assertRaisesRegex(ValueError,"Random dungeon"):
                validate(body,None,{})

    def test_count_sources_once_and_keep_them_disjoint_from_fixed_drops(self):
        self.assertEqual(sum(r["randomCount"] for r in choices()),41)
        book=Buyouts([])
        add_drops(book,list(conditional_drops()),random_properties=True)
        variants={v for v in book.drops if v.suffix}
        self.assertEqual(len(variants),1182)
        self.assertEqual(sum(len(book.drops[v]) for v in variants),1217)
        for slug,rows in conditional_drops().items():
            self.assertEqual(locations()[slug]["kind"],"dungeon")
            for row in rows:
                self.assertNotIn(Variant(row["id"]),book.drops)
                self.assertEqual(len(set(row["suffixes"])),len(row["suffixes"]))
                for suffix in row["suffixes"]:
                    routes=book.drops[Variant(row["id"],suffix)]
                    self.assertTrue(any(r["npcId"]==row["npcId"] and r["location"]==slug and
                                        r["randomSuffix"]==suffix for r in routes))
