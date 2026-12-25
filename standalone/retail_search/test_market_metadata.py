from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest

from .market_metadata import ENGINE, page_status, reconcile, scope_rows


class MetadataReplay(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        fields = dict(itemClassId=4, itemSubclassId=1, inventoryType=1)
        request = dict(
            key="a", change={"itemId": 101}, lots=[[11, 2], [127, 1]], **fields
        )
        raw = json.dumps(
            dict(spec="example", characterLevel=90, variants=[request])
        ).encode()
        (self.root / "eu.example.input.json").write_bytes(raw)
        self.rows = [
            dict(
                snapshot="eu",
                spec="example",
                realm=realm,
                eligible_variants=1,
                eligible_lots=n,
            )
            for realm, n in request["lots"]
        ]
        self.path = self.root / "eu.example.pages" / "00000.json"
        self.path.parent.mkdir()
        self.item = dict(
            key="a",
            itemId=101,
            metadataVersion=3,
            itemLevel=90,
            requiredLevel=80,
            enhancements=dict(status="verified"),
            **fields
        )
        self.page = dict(
            source=sha256(raw).hexdigest(),
            build="binary",
            result=dict(engine=ENGINE, variants=[self.item]),
        )

    def save(self):
        self.path.write_text(json.dumps(self.page))

    def test_incomplete_is_never_an_accepted_or_rejected_variant(self):
        with self.assertRaises(FileNotFoundError):
            reconcile(self.root, "binary", self.rows)
        summary = reconcile(self.root, "binary", self.rows, partial=True)[0]
        self.assertEqual(summary["lots"], dict(pending=3))
        self.save()
        summary = reconcile(self.root, "binary", self.rows)[0]
        self.assertEqual(summary["lots"], dict(native_resolved=3))
        self.assertEqual(summary["variants"], dict(native_resolved=1))

    def test_checks_actor_build_position_and_counts_even_in_partial_mode(self):
        self.save()
        with self.assertRaises(ValueError):
            reconcile(self.root, "different", self.rows, partial=True)
        for obj, key, bad in [
            (self.page, "source", "changed"),
            (self.item, "key", "b"),
            (self.rows[1], "eligible_lots", 2),
            (self.page["result"], "variants", []),
        ]:
            before = obj[key]
            obj[key] = bad
            self.save()
            with self.assertRaises(ValueError):
                reconcile(self.root, "binary", self.rows, partial=True)
            obj[key] = before

    def test_wrapped_levels_and_catalog_conflicts_are_gaps(self):
        self.item["inventoryType"] = 12
        self.save()
        self.assertEqual(
            reconcile(self.root, "binary", self.rows)[0]["lots"],
            dict(catalog_mismatch=3),
        )
        self.item.update(error="item_variant_unverified", itemLevel=4294967291)
        self.save()
        self.assertEqual(
            reconcile(self.root, "binary", self.rows)[0]["lots"], dict(invalid_level=3)
        )

    def test_native_zero_level_is_distinct_from_failed_probe(self):
        self.item.update(error="item_variant_unverified", itemLevel=0)
        self.save()
        self.assertEqual(
            reconcile(self.root, "binary", self.rows)[0]["variants"],
            dict(invalid_level=1),
        )
        self.item.update(error="probe_failed")
        self.save()
        self.assertEqual(
            reconcile(self.root, "binary", self.rows)[0]["variants"],
            dict(native_error=1),
        )

    def test_old_frost_probes_cannot_enter_final_report(self):
        self.save()

        def read(partial):
            return page_status(
                self.path,
                [{}],
                self.page["source"],
                "binary",
                partial,
                "isolated-main-hand-v1",
            )

        self.assertEqual(read(True), ["pending"])
        with self.assertRaisesRegex(ValueError, "stale probe"):
            read(False)

    def test_metadata_scope_includes_specializations_without_damage_models(self):
        rows = [
            dict(spec=spec)
            for spec in ("holy-paladin", "mistweaver-monk", "holy-priest")
        ]
        self.assertEqual(scope_rows(iter(rows), "items"), rows[:2])
        self.assertEqual(scope_rows(iter(rows), "combat"), rows[2:])
        self.assertEqual(scope_rows(iter(rows), "all"), rows)
        with self.assertRaises(ValueError):
            scope_rows(rows, "partial")
