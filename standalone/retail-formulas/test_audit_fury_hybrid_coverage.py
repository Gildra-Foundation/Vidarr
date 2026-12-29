"""Audit integrity and interpretation of the frozen Fury rank controls."""

from collections import Counter
import random
import unittest

import audit_fury_hybrid_coverage as coverage


class RankAudit(unittest.TestCase):
    def setUp(self):
        self.data = coverage.inputs()

    def test_published_report_and_disjoint_coverage(self):
        rows = coverage.audit(self.data)
        self.assertEqual(coverage.render(rows), coverage.REPORT.read_bytes())
        self.assertEqual(len(rows), 132)
        self.assertEqual(
            Counter(r["tree"] for r in rows if r["probe_profiles"]),
            {"Warrior": 26, "Fury": 27, "Slayer": 3, "Mountain Thane": 7},
        )
        for p, (base, changed, outside) in {
            "Elkardia": (70, 28, 17),
            "MID1": (75, 22, 18),
            "MID2": (75, 22, 18),
        }.items():
            counts = Counter(r[p + "_case"] for r in rows)
            self.assertEqual((counts["base"], counts["outside"]), (base, outside))
            self.assertEqual(
                Counter(r[p + "_observed"] for r in rows),
                {"zero": 17, "changed": changed, "-": base + outside},
            )

    def test_selected_rank_zero_gain_and_absent_branch_are_distinct(self):
        report = coverage.by_rank(coverage.audit(self.data))
        self.assertEqual(report[137003, 2]["MID2_case"], "base")
        self.assertEqual(report[137003, 2]["MID2_gain_pct"], "-")
        self.assertEqual(report[137003, 1]["MID2_case"], "linked_rank")
        self.assertEqual(report[112285, 1]["MID1_case"], "choice")
        self.assertEqual(report[112285, 1]["MID1_removed"], "112284@1")
        self.assertEqual(report[112285, 1]["Elkardia_case"], "add")
        self.assertEqual(report[117394, 1]["Elkardia_observed"], "zero")
        self.assertEqual(report[117394, 1]["MID1_case"], "outside")

    def test_archive_digest_pins_the_original_inputs(self):
        for path, digest in coverage.SOURCES.values():
            with self.subTest(path=path), self.assertRaises(ValueError):
                coverage.archive(path, digest[::-1])

    def test_probe_order_is_irrelevant_but_each_row_is_needed(self):
        expected = coverage.audit(self.data)
        rng = random.Random(510071)
        for group in ("profiles", "thane", "slayer"):
            rows = self.data[group]
            rng.shuffle(rows)
            self.assertEqual(coverage.audit(self.data), expected)
            for i in range(len(rows)):
                with self.subTest(group=group, i=i), self.assertRaises(ValueError):
                    coverage.audit(dict(self.data, **{group: rows[:i] + rows[i + 1 :]}))
            with self.assertRaises(ValueError):
                coverage.audit(dict(self.data, **{group: rows + [rows[0]]}))

    def test_probe_semantics_are_checked_even_after_decoding(self):
        for source, entry, changes in [
            ("thane", 137003, dict(removed="137003@2", entries="70")),
            ("thane", 137003, dict(removed="137003@1,137002@1")),
            ("slayer", 123409, dict(removed="123770@1")),
            ("slayer", 112224, dict(rank="2")),
            ("slayer", 112224, dict(profile="MID2")),
            ("thane", 112224, dict(name="Wrong name")),
            ("thane", 112224, dict(entries="70")),
            ("thane", 112224, dict(status="unsupported_112224")),
            ("thane", 112224, dict(seed="510061")),
            ("slayer", 112224, dict(groups="0")),
            ("thane", 112188, dict(gain_pct="0.00000000001")),
            ("slayer", 112224, dict(dps="nan")),
            ("thane", 112224, dict(gain_pct="0")),
            ("slayer", 112224, dict(gain_se_pp="100")),
            ("thane", 112224, dict(se="-1")),
            ("thane", 0, dict(entries="71")),
        ]:
            rows = self.data[source].copy()
            i = next(i for i, row in enumerate(rows) if int(row["entry"]) == entry)
            rows[i] = dict(rows[i], **changes)
            with self.subTest(entry=entry, changes=changes), self.assertRaises(
                ValueError
            ):
                coverage.audit(dict(self.data, **{source: rows}))

    def test_stationary_guard_is_never_reused_as_hybrid_evidence(self):
        expected = coverage.audit(self.data)
        for row in self.data["profiles"]:
            row["selected_guard"] = "blocked"
            row["individual_admission"] = "missing"
        self.assertEqual(coverage.audit(self.data), expected)
