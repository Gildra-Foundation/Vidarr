from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest

from .hybrid_stats import NAMES, mask
from .market_metadata import ENGINE
from .market_projection import attributes, socket_id
from .market_recheck import recheck


class PrimaryProjection(unittest.TestCase):
    def test_missing_socket_metadata_is_not_zero(self):
        for value in (None, False, -1, 1.5, 2**32):
            with self.assertRaises(ValueError):
                socket_id(
                    dict(enhancements=dict(status="verified", socketBonusId=value))
                )
        self.assertEqual(
            socket_id(dict(enhancements=dict(status="verified", socketBonusId=0))), 0
        )

    def test_synthetic_components_cannot_feed_two_attributes(self):
        item = {key: 1 << n for n, key in enumerate(NAMES)}
        stats = [0] * 46
        item["gildra_applied_stats_v1"] = stats
        stats[0], stats[1], stats[3] = 30, 32, 64
        self.assertEqual(mask(item, 72), (30, 32, 64))
        stats[1] += 8
        with self.assertRaises(ValueError):
            mask(item, 72)
        stats[0], stats[1], stats[3] = 16, 35, 68
        self.assertEqual(mask(item, 270), (16, 35, 68))
        with self.assertRaises(ValueError):
            mask(item, 72)

    def test_projection_rejects_missing_or_malformed_applied_vector(self):
        for v in [None, [0] * 45, [0] * 47, [1.2] + [0] * 45, [True] + [0] * 45]:
            with self.assertRaises(ValueError):
                attributes(dict(appliedStatsV1=v, stats={}))

    def test_recheck_keeps_one_control_and_every_failure(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            target = root / "retry"
            target.mkdir()
            spec = "eu.fury-warrior"
            fields = dict(inventoryType=1, itemClassId=4, itemSubclassId=4)
            requests = [
                dict(key=k, change=dict(itemId=1, slot="head", modifiers=[]), **fields)
                for k in ("ok", "other", "bad", "dropped", "missing")
            ]
            file = spec + ".input.json"
            (root / file).write_text(
                json.dumps(
                    dict(spec="fury-warrior", characterLevel=90, variants=requests)
                )
            )
            for cohort in ("combat", "items"):
                counts = {spec: dict(resolved=4)} if cohort == "combat" else {}
                (root / (cohort + ".json")).write_text(json.dumps(dict(counts=counts)))
                (root / (cohort + ".txt")).write_text(
                    "".join(
                        f"72 {spec} {r['key']} head {int(r['key']=='dropped')} 0 0 0 0 0 0 0 0 0\n"
                        for r in requests[:-1]
                    )
                    if counts
                    else ""
                )
                (root / (cohort + ".current")).write_text(
                    f"{spec} bad head\n" if counts else ""
                )
            recheck(root, root, target, "build", None, True)
            raw = (target / file).read_bytes()
            rows = json.loads(raw)["variants"]
            self.assertEqual(
                [r["key"] for r in rows], ["ok", "bad", "dropped", "missing"]
            )
            native = [
                dict(
                    **fields,
                    key=r["key"],
                    itemId=1,
                    itemLevel=90,
                    requiredLevel=80,
                    metadataVersion=3,
                    enhancements=dict(status="verified"),
                    stats={},
                    appliedStatsV1=[0] * 46,
                )
                for r in rows
            ]
            native[-1].update(itemLevel=0, error="item_variant_unverified")
            pages = target / (spec + ".pages")
            pages.mkdir()
            (pages / "00000.json").write_text(
                json.dumps(
                    dict(
                        build="build",
                        source=sha256(raw).hexdigest(),
                        result=dict(engine=ENGINE, variants=native),
                    )
                )
            )
            with (root / "output").open("w") as out:
                totals = recheck(root, root, target, "build", out)
                self.assertEqual(
                    totals,
                    {
                        "control.native_resolved": 1,
                        "filtered.native_resolved": 1,
                        "conflict.native_resolved": 1,
                        "rejected.invalid_level": 1,
                    },
                )
                with self.assertRaises(ValueError):
                    recheck(root, root, target, "old-build", out)
