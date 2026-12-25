"""Optional persistent cache for deterministic offline SimC screening runs."""

from contextlib import closing
import hashlib
import json
import math
from pathlib import Path
import sqlite3

# Neither the independent full pass nor 2,000-iteration finalists can
# consume a score from the shortlist. Finalists are always measured live.
PHASES = {"screen", "retained-screen", "guard", "fill", "full", "retained-full"}


def engine_id(binary):
    # Same-size rebuilds can retain the same filesystem timestamps.
    with Path(binary).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def signature(engine, profile, spec, stage, n, seed, encounter):
    if stage not in PHASES:
        raise ValueError("unapproved cache phase")
    return (
        "native-trinkets-v1",
        engine,
        profile,
        spec,
        stage,
        n,
        seed,
        "threads=1",
        "vary_combat_length=0",
        *encounter.timing(120),
        *encounter.arguments(),
    )


def identity(signature, request, variants):
    # The encoded request includes slot order, bonus IDs, tuning and drop
    # levels. Also bind the validation assumptions used by the replay.
    proof = [
        (v["level"], v["setId"], v["drivers"], v.get("inactiveUse")) if v else None
        for v in variants
    ]
    return json.dumps([signature, request, proof], separators=(",", ":"))


def execute(path, signature, keys, evaluate):
    """SQLite lives on the calling thread. No DB lock is held during simulation."""
    with closing(sqlite3.connect(path, timeout=30)) as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS measurements (id TEXT PRIMARY KEY, score TEXT NOT NULL) WITHOUT ROWID"
        )
        results = {}
        pending = {}
        for request, key in keys.items():
            row = db.execute(
                "SELECT score FROM measurements WHERE id=?", (key,)
            ).fetchone()
            if row:
                score = json.loads(row[0])
                if (
                    score["n"] != signature[5]
                    or score["seed"] != signature[6]
                    or not math.isfinite(score["dps"])
                    or score["dps"] <= 0
                    or not math.isfinite(score["se"])
                    or score["se"] < 0
                ):
                    raise ValueError("invalid cached native score")
                results[request] = score
            else:
                pending[request] = key
        fresh = dict(evaluate(pending))
        if fresh.keys() != pending.keys():
            raise ValueError("incomplete native cache batch")
        with db:
            db.executemany(
                "INSERT OR IGNORE INTO measurements VALUES (?,?)",
                (
                    (key, json.dumps(fresh[r], allow_nan=False))
                    for r, key in pending.items()
                ),
            )
        results.update(fresh)
        return results, len(pending)


class IncompleteCoverage(Exception):
    """At least one exact measurement would require a live simulation."""


def require_cached(pending):
    if pending:
        raise IncompleteCoverage
    return {}
