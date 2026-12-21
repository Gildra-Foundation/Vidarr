import unittest

from observed_rates import BASE, extract


class PublishedRates(unittest.TestCase):
    def setUp(self):
        self.html = (f'<link rel="canonical" href="{BASE}sample">'
                     '<article id="boss-3" class="dgb"><h3>Bob</h3>'
                     '<li class="dgi"><span id="tip-15"><span class="dgi-chance">Drop chance: 12.5%</span></span></li>'
                     '<p class="dgb-kills">Drop chances from 1,200 kills.</p></article>')
        self.rows = [dict(id=15, npcId=10, boss="Bob")]

    def test_only_exact_encounters_with_sample_size(self):
        def samples(page):
            return extract("sample", page, self.rows)["samples"]
        self.assertEqual(samples(self.html), {"10/15":[12.5,1200,3]})
        for old, new in (("Bob","Alice"), ("tip-15","tip-16"), ("1,200","0"),
                         ("1,200","unknown"), ("12.5%","101%"), ("12.5%","0%")):
            self.assertEqual(samples(self.html.replace(old, new)), {})
        self.rows.append(dict(id=15,npcId=11,boss="Bob"))
        self.assertEqual(samples(self.html), {})
        with self.assertRaises(ValueError):
            samples(self.html.replace(BASE, "https://example.invalid/"))

    def test_rare_badge_is_distinct_from_the_boss_name(self):
        def samples(title):
            return extract("sample", self.html.replace("Bob",title),self.rows)["samples"]
        self.assertEqual(samples('Bob<span class="dgb-rare">Rare</span>'),{"10/15":[12.5,1200,3,1]})
        for title in ("BobRare", "Bob Rare", 'Bob<span>Rare</span>', 'Alice<span class="dgb-rare">Rare</span>'):
            self.assertEqual(samples(title),{})

    def test_conflicting_samples_not_added_or_overwritten(self):
        other = self.html[self.html.index("<article"):].replace("12.5%", "25%")
        with self.assertRaises(ValueError):
            extract("sample", self.html+other, self.rows)
