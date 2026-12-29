from pathlib import Path
import signal
import tempfile
import subprocess
import unittest
from unittest.mock import patch

import mutate_fury
from mutate_fury import FILTERS, MUTATIONS, ROOT, SUITES, cargo_test, classify, replace


class MutantChecks(unittest.TestCase):
    def test_copy_keeps_nested_rust_modules_and_excludes_build_artifacts(self):
        def check_copy(crate, writer, suite):
            self.assertEqual((crate / nested).read_text(), "fn test() {}")
            self.assertFalse((crate / "target").exists())
            return True

        with tempfile.TemporaryDirectory() as work:
            root = Path(work) / "formulas"
            nested = Path("fury/many/tests/focus.rs")
            (root / nested.parent).mkdir(parents=True)
            (root / nested).write_text("fn test() {}")
            (root / "target").mkdir()
            (root.parent / "fury-poc").mkdir()
            (root.parent / "fury-poc/hero.simc").write_text("")
            argv = ["mutate_fury", str(root.parent / "result.csv")]
            with (
                patch("mutate_fury.ROOT", root),
                patch("mutate_fury.run", check_copy),
                patch("sys.argv", argv),
            ):
                self.assertEqual(mutate_fury.main(), 0)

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

    @patch("mutate_fury.os.killpg")
    @patch("mutate_fury.subprocess.Popen")
    def test_timeout_stops_the_process_group_and_invalidates_the_result(
        self, popen, killpg
    ):
        child = popen.return_value.__enter__.return_value
        child.pid = 1234
        child.communicate.side_effect = [
            subprocess.TimeoutExpired("cargo", 180),
            ("test partial ... FAILED", ""),
        ]
        result = cargo_test(ROOT, FILTERS)
        self.assertTrue(popen.call_args.kwargs["start_new_session"])
        killpg.assert_called_once_with(1234, signal.SIGKILL)
        self.assertEqual(classify(result.returncode, result.stdout, None)[0], "invalid")

    def test_successful_gear_output_cannot_qualify_for_the_priority_suite(self):
        filters, _ = SUITES["gear"]
        output = "".join(f"test {prefix}example ... ok\n" for prefix in filters)
        output += "test result: ok. 2 passed; 0 failed; 0 ignored; 0 measured;"
        self.assertEqual(classify(0, output, None, filters)[0], "clean")
        self.assertEqual(classify(0, output, None)[0], "invalid")
        self.assertEqual(SUITES["fury"], (FILTERS, MUTATIONS))

    def test_every_mutation_alters_one_production_site_only(self):
        names = set()
        for _, mutations in SUITES.values():
            self.check_sites(mutations, names)

    def check_sites(self, mutations, names):
        for name, path, old, new in mutations:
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
