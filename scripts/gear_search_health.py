"""Summarize gear_search JSON events from dev container logs on stdin."""
from collections import Counter
import json
import math
import sys


def summary(lines):
    out = {}
    for line in lines:
        try:
            event = json.loads(line)
        except (ValueError, TypeError):
            continue
        if not isinstance(event, dict) or event.get("event") != "gear_search":
            continue
        game = event.get("game")
        state = event.get("state")
        if game not in ("forever", "retail") or state not in (
            "done", "completed", "error", "failed", "cancelled", "interrupted", "stalled", "queued"
        ):
            continue
        row = out.setdefault(game, dict(states=Counter(), activeMs=[], totalMs=[]))
        row["states"][state] += 1
        if state in ("done", "completed"):
            for key in ("activeMs", "totalMs"):
                value = event.get(key)
                if type(value) is int and value >= 0:
                    row[key].append(value)
    for row in out.values():
        for key in ("activeMs", "totalMs"):
            values = sorted(row[key])
            row[key] = {f"p{p}": values[math.ceil(p*len(values)/100)-1]
                        for p in (50, 95, 100)} if values else None
        row["alerts"] = sum(row["states"][state] for state in ("failed", "error", "interrupted", "stalled"))
    return out


if __name__ == "__main__":
    report = summary(sys.stdin)
    print(json.dumps(report, indent=2))
    if any(row["alerts"] for row in report.values()):
        sys.exit(1)
