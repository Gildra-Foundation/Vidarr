"""Inject faults in a copy and re-sign result records before checking them."""

from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from audit_market import audit, TRIALS


class Reporting(unittest.TestCase):
    def test_tampering(self):
        src = Path(__file__).parent / "runs"
        summary, intervals, _ = audit(src)
        self.assertEqual((len(summary), len(intervals)), (4, 48))
        for fault in (
            "race",
            "level",
            "reuse_seed",
            "priority",
            "price",
            "missing",
            "profile",
            "frozen",
            "views",
            "memory",
            "leader",
            "gain",
        ):
            with self.subTest(fault=fault), TemporaryDirectory() as work:
                tmp = Path(work)
                logs = [
                    json.loads(line)
                    for line in (src / "runs.jsonl").read_text().splitlines()
                ]
                for label in TRIALS:
                    name = f"{label}.json"
                    rows = json.loads((src / name).read_bytes())
                    r = rows[0]
                    stage = r[r["summary"]["stage"]]
                    if fault == "race":
                        r["actor"]["race"] = "troll"
                    if fault == "level":
                        r["actor"]["level"] = 90
                    if fault == "profile":
                        r["audit"]["profile_sha256"] = r["actor"]["profile_sha256"] = (
                            "0" * 64
                        )
                    if fault == "reuse_seed" and label == "deep_b":
                        r["frozen"]["seed"] = r["checked"]["seed"] = TRIALS["deep_a"][1]
                    if fault == "priority" and label == "plate":
                        r["frozen"]["priority_model"] = "fixed"
                    if fault == "price":
                        stage["ranking"][0]["price"] += 1
                    if fault == "missing" and label == "control":
                        stage["ranking"].pop()
                    if fault == "frozen" and label == "deep_a":
                        r["frozen"]["predictions"][0]["priority"] += 1
                    if fault == "leader" and label == "plate":
                        r["summary"]["leader"] += 1
                    if fault == "gain" and label == "deep_b":
                        stage["ranking"][0]["gain_pct"] += 1
                    data = json.dumps(rows).encode()
                    (tmp / name).write_bytes(data)
                    for log in logs:
                        if log["label"] == label:
                            log["digest"] = sha256(data).hexdigest()
                            log["complete"]["jobs"][0] = r["summary"]
                            if fault == "views":
                                log["resources"]["wearer_views"] = 2
                            if fault == "memory":
                                log["max_rss_kib"] = 192 * 1024 + 1
                (tmp / "runs.jsonl").write_text("\n".join(map(json.dumps, logs)))
                with self.assertRaises(ValueError):
                    audit(tmp)
                print("REJECTED", fault)


if __name__ == "__main__":
    unittest.main()
