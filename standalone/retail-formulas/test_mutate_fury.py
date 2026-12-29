import unittest

from mutate_fury import FILTERS, MUTATIONS, ROOT, classify, replace


class MutantChecks(unittest.TestCase):
    def test_only_a_complete_run_with_the_same_tests_can_kill(self):
        names = [prefix + "example" for prefix in FILTERS]
        ok = "".join(f"test {n} ... ok\n" for n in names)
        ok += "test result: ok. 2 passed; 0 failed; 0 ignored; 0 measured;"
        state, baseline = classify(0, ok, None)
        self.assertEqual(state, "clean")
        self.assertEqual(classify(0, ok, baseline)[0], "survived")
        failed = ok.replace(" ... ok", " ... FAILED", 1).replace(
            "ok. 2 passed; 0 failed", "FAILED. 1 passed; 1 failed"
        )
        self.assertEqual(classify(101, failed, baseline)[0], "killed")
        for code, output, old in [
            (101, failed, None),  # dirty baseline
            (101, "error: could not compile", baseline),
            (101, failed.split("test result:")[0], baseline),
            (101, failed.replace(names[0], names[0] + "_new"), baseline),
            (0, "test result: ok. 0 passed; 0 failed; 0 ignored;", None),
            (-9, failed, baseline),
            (0, failed, baseline),
            (101, ok, baseline),
        ]:
            with self.subTest(code=code, output=output):
                self.assertEqual(classify(code, output, old)[0], "invalid")

    def test_every_mutation_alters_one_production_site_only(self):
        names = set()
        for name, path, old, new in MUTATIONS:
            self.assertNotIn(name, names)
            names.add(name)
            with self.subTest(name=name):
                src = (ROOT / path).read_text()
                mutated = replace(src, old, new)
                self.assertNotEqual(src, mutated)
                self.assertEqual(
                    src.split("#[cfg(test)]", 1)[1], mutated.split("#[cfg(test)]", 1)[1]
                )
        for bad in ["missing", "x x", "#[cfg(test)] x"]:
            with self.assertRaises(ValueError):
                replace(bad, "x", "y")
