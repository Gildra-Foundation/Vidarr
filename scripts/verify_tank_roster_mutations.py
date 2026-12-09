"""Inject faults into copies of real, anonymized Retail measurements."""
import json
from pathlib import Path
import sys

from gear_tank_roster import audit, verify
from gear_tank_load import compare_runs, verify as check_load


def mutations(folder):
    rejected = []
    for spec in (66, 73, 104, 250):
        audit(folder, spec)
        for case in ("seed", "attack", "sample", "swap", "priority", "eligible", "uncertainty", "engine"):
            direct = json.loads((folder/f"direct{spec}.json").read_bytes())
            actual = json.loads((folder/f"serial{spec}.json").read_bytes())
            mixed = direct["rows"][0]["mixed"]
            selected = next(r for r in actual["rows"] if r["eligible"])
            if case == "seed":
                mixed[1]["seed"] = mixed[0]["seed"]
            elif case == "attack":
                mixed[0]["sources"]["spell_nuke"]["executions"] = 0
            elif case == "sample":
                selected["tank"][2]["after"]["samples"] -= 1
            elif case == "swap":
                direct["rows"].pop()
            elif case == "priority":
                actual["priority"][0]["count"] += 1
            elif case == "eligible":
                selected["eligible"] = False
            elif case == "uncertainty":
                selected["comparisons"][0]["margin"] += 5
            else:
                selected["tank"][1]["engine"] = "unverified"
            try:
                verify(spec, direct, actual)
            except ValueError as exc:
                rejected.append(dict(spec=spec, case=case, reason=str(exc)))
            else:
                raise ValueError(f"{spec} accepted {case}")
    for spec in (268, 581):
        raw = (folder/f"all{spec}-bench.json").read_bytes()
        check_load(json.loads(raw))
        for case in ("deadline", "capacity", "failed", "candidate", "profile", "recommendation"):
            doc = json.loads(raw)
            row = next(r for r in doc["rows"] if r["eligible"])
            if case == "deadline":
                doc["elapsedMs"] = 600_000
            elif case == "capacity":
                doc["peak"] += 1
            elif case == "failed":
                doc["responses"]["503"] = 1
            elif case == "candidate":
                doc["rows"].pop()
            elif case == "profile":
                row["tank"][2]["after"]["profile"] = "magic"
            else:
                row["eligible"] = False
            try:
                check_load(doc)
            except ValueError as exc:
                rejected.append(dict(spec=spec, case=case, reason=str(exc)))
            else:
                raise ValueError(f"{spec} accepted {case}")
        fast = (folder/"fast"/f"all{spec}-bench.json").read_bytes()
        compare_runs(json.loads(raw), json.loads(fast))
        for case in ("skipped_winner", "wrong_delta", "wrong_count"):
            doc = json.loads(fast)
            row = next(r for r in doc["rows"] if r["eligible"])
            if case == "skipped_winner":
                row["tank"].pop()
                row["comparisons"].pop()
            elif case == "wrong_delta":
                row["comparisons"][0]["delta"] += 1
            else:
                doc["executions"] += 1
                doc["responses"]["201"] += 1
                doc["times"].append(1)
            try:
                compare_runs(json.loads(raw), doc)
            except ValueError as exc:
                rejected.append(dict(spec=spec, case=case, reason=str(exc)))
            else:
                raise ValueError(f"{spec} accepted {case}")
    return rejected


if __name__ == "__main__":
    print(json.dumps(mutations(Path(sys.argv[1])), indent=2))
