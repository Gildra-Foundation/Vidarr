"""Change archived evidence, recomputing file hashes for semantic failures."""

from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from record_cli import HERE, encode
from verify import verify


class Audit(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for file in (HERE / "runs").iterdir():
            (self.root / file.name).write_bytes(file.read_bytes())

    def edit(self, name, change):
        report = self.root / f"{name}.json"
        rows = json.loads(report.read_bytes())
        change(rows)
        data = (encode(rows) + "\n").encode()
        report.write_bytes(data)
        log = self.root / "runs.jsonl"
        entries = [json.loads(v) for v in log.read_text().splitlines()]
        for entry in entries:
            if entry["mode"] == name:
                entry["digest"] = sha256(data).hexdigest()
        log.write_text("".join(encode(entry) + "\n" for entry in entries))

    def test_repeat_is_required(self):
        log = self.root / "runs.jsonl"
        log.write_text("".join(log.read_text().splitlines(True)[:-1]))
        with self.assertRaises(ValueError):
            verify(self.root)

    def test_faction_swap_on_both_paths(self):
        for mode in ("plate", "control"):
            self.edit(
                mode, lambda rows: rows[1]["actor"].update(race="dracthyr_alliance")
            )
        with self.assertRaisesRegex(ValueError, "dracthyr_horde"):
            verify(self.root)

    def test_equal_factions_require_equal_priorities(self):
        def change(rows):
            rows[1]["frozen"]["predictions"][0]["priority"] += 1

        for mode in ("plate", "control"):
            self.edit(mode, change)
        with self.assertRaisesRegex(ValueError, "81.*dracthyr"):
            verify(self.root)

    def test_dropped_candidate(self):
        self.edit("control", lambda rows: rows[0]["control"]["ranking"].pop())
        with self.assertRaisesRegex(ValueError, "81-draenei"):
            verify(self.root)

    def test_original(self):
        self.assertEqual(len(verify(self.root)), 12)


if __name__ == "__main__":
    unittest.main(verbosity=2)
