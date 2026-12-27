from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from .fury90_enhanced_search import retain, check_receipts


class MixedStages(TestCase):
    def test_multi_baskets_reach_refinement_even_after_noisy_first_pass(self):
        def proposal(n, gear=False):
            return SimpleNamespace(
                picks=(1,) if gear else (),
                enhancements=SimpleNamespace(parts=list(range(n))),
            )

        rows = {k: proposal(k, k == 3) for k in range(1, 6)}
        top = {0: {1: rows[1]}}
        retain(top, {0: rows})
        self.assertEqual(list(top[0]), [1, 2, 4, 5])

    def test_native_receipts_bind_content_count_position_and_total(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            p = root / "picker"
            p.mkdir()
            line = b'{"total":7}'
            (p / "incoming.jsonl").write_bytes(line + b"\n")
            manifest = dict(count=1, sha256=sha256(line + b"\n").hexdigest())
            (p / "run.json").write_text(json.dumps(dict(incoming=manifest)))
            result = p / "incoming-receipts.jsonl"
            r = dict(total=7, index=0, receipt=sha256(line).hexdigest())
            result.write_text(json.dumps(r))
            check_receipts(root)
            for data in (
                "",
                json.dumps(dict(r, total=6)),
                json.dumps(dict(r, index=1)),
                json.dumps(dict(r, receipt="bad")),
            ):
                result.write_text(data)
                with self.assertRaises(ValueError):
                    check_receipts(root)
