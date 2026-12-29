from copy import deepcopy
import json
import unittest

from verify import HERE, BASE, KEY, budget


class Audit(unittest.TestCase):
    def test_bad_confirmations(self):
        rows = json.loads((BASE / f"plate-{KEY}.json").read_bytes())
        raw = json.loads((HERE / "joined/resources.jsonl").read_text().splitlines()[0])
        base = raw["resources"]
        budget(base, rows)
        for edit in [
            lambda r, b: b["jobs"].reverse(),
            lambda r, b: b["jobs"].pop(),
            lambda r, b: b["jobs"].append(0),
            lambda r, b: b.update(workers=b["workers"] + 1),
            lambda r, b: b.update(reserved_bytes=0),
            lambda r, b: b.update(candidates=6),
            lambda r, b: b.update(before=0),
            lambda r, b: r["refinement_workers"].__setitem__(0, 1),
            lambda r, b: r["refinement_batches"].pop(),
        ]:
            with self.subTest(line=edit.__code__.co_firstlineno):
                modified = deepcopy(base)
                edit(modified, modified["refinement_batches"][0])
                with self.assertRaises(ValueError):
                    budget(modified, rows)


if __name__ == "__main__":
    unittest.main()
