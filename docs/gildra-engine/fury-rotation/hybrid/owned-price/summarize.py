"""Reconcile both intake paths and all rejections of expensive source rows."""

from collections import Counter
import csv
from pathlib import Path
import sys


def reconcile(raw, output):
    text = raw.read_text()
    if "test result: ok. 1 passed" not in text:
        raise ValueError("incomplete audit")
    counts = {}
    reasons = {}
    for key, name, header in (
        (
            "OWNED",
            "rows",
            "snapshot,realm,wearer,rows,expensive,regular_ok,old_key_ok,new_key_ok",
        ),
        ("REASON", "reasons", "snapshot,realm,wearer,reason,count"),
    ):
        lines = [s.split(key + " ", 1)[1] for s in text.splitlines() if key + " " in s]
        with (output / (name + ".csv")).open("w") as stream:
            print(header, *lines, sep="\n", file=stream)
        for snapshot, realm, wearer, *fields in csv.reader(lines):
            k = snapshot, realm, wearer
            if key == "OWNED":
                if k in counts:
                    raise ValueError(k)
                counts[k] = list(map(int, fields))
            else:
                reason, n = fields
                result = reasons.setdefault(k, {})
                if reason in result or reason in (
                    "level_unknown",
                    "bid_only",
                    "over_budget",
                ):
                    raise ValueError((k, reason))
                result[reason] = int(n)
    if len(counts) != 42 or counts.keys() != reasons.keys():
        raise ValueError("missing realm or wearer")
    totals = {}
    for k, values in counts.items():
        rows, high, regular, old, new = values
        if sum(reasons[k].values()) != high or reasons[k]["accepted"] != old + new:
            raise ValueError(k)
        bucket = totals.setdefault(k[2], Counter())
        bucket.update(
            dict(
                rows=rows,
                high=high,
                regular=regular,
                old=old,
                new=new,
                accepted=old + new,
            )
        )
    if len(totals) != 3:
        raise ValueError("missing wearer")
    for actor, total in totals.items():
        if total["rows"] != 428022 or total["high"] != 269707:
            raise ValueError(actor)
        print(actor, dict(total))


if __name__ == "__main__":
    reconcile(Path(sys.argv[1]), Path(sys.argv[2]))
