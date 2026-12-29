"""Corrupt both copies of a result and recompute digests to test the audit itself."""

from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from verify import verify


class Reporting(unittest.TestCase):
    def test_tampering(self):
        src = Path(__file__).parent / "runs"
        self.assertEqual(len(verify(src)), 6)
        for label in [
            "time",
            "level",
            "race",
            "price",
            "missing",
            "seed",
            "views",
            "summary",
        ]:
            with self.subTest(field=label), TemporaryDirectory() as work:
                dest = Path(work)
                logs = [
                    json.loads(line)
                    for line in (src / "runs.jsonl").read_text().splitlines()
                ]
                for mode in ("plate", "control"):
                    data = json.loads((src / f"{mode}.json").read_bytes())
                    row = data[1]
                    check = row["checked" if mode == "plate" else "control"]
                    if label == "time":
                        row["actor"]["race"] = "night_elf_night"
                    if label == "level":
                        row["actor"]["level"] = 90
                    if label == "race":
                        row["actor"]["race"] = "gnome"
                    if label == "price":
                        check["ranking"][0]["price"] += 1
                    if label == "missing" and mode == "control":
                        check["ranking"].pop()
                    if label == "seed":
                        check["seed"] += 1
                    if label == "summary" and mode == "plate":
                        row["summary"]["no_purchase"] = True
                    blob = json.dumps(data).encode()
                    (dest / f"{mode}.json").write_bytes(blob)
                    for log in logs:
                        if log["mode"] == mode:
                            log["digest"] = sha256(blob).hexdigest()
                            log["complete"]["jobs"][1] = row["summary"]
                            if label == "views":
                                log["resources"]["wearer_views"] = 6
                (dest / "runs.jsonl").write_text("\n".join(map(json.dumps, logs)))
                with self.assertRaises(ValueError):
                    verify(dest)


if __name__ == "__main__":
    unittest.main()
