"""Exact replacement commands and verified auction plans for the archived Thane."""

from hashlib import sha256
import json

from .fury81_probe import command

PLANS = "d78c5b0e14b3a478c397a10b218fb8fadc92cdd82012374b2994de213a501f08"


def commands(row):
    return tuple(command(x["change"], x["slot"]) for x in row["parts"])


def plans(folder):
    raw = (folder / "plans.jsonl").read_bytes()
    if sha256(raw).hexdigest() != PLANS:
        raise ValueError("unverified receipts")
    return list(map(json.loads, raw.splitlines()))
