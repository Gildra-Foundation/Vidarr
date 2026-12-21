"""Cross-check every hundredth across the supported haste range."""

import argparse
import hashlib
import json
from fractions import Fraction
from pathlib import Path

from gear_healing_audit import checksum, differences
from verify_healer_timing import factors, read, replay


def sweep(folder):
    books = folder / "healer-books.json"
    profiles = folder / "healer-profiles.json"
    source = folder / "healer-sweep.json"
    if (
        checksum(json.loads(books.read_bytes()))
        != "5d5e5120d5b1a4ed0a9b20cb0351d2e44eeeadfb28eef1b4f84a45e11fbab0d3"
        or checksum(json.loads(profiles.read_bytes()))
        != "710e7fad0b73ac7deea7ddb04197fc9e209760b675d410c2c9f399eb3247ea91"
    ):
        raise ValueError("Unexpected spells or profiles")
    spellbook = read(books)
    inputs = {r["spec"]: factors(r["stats"], {}) for r in read(profiles)}
    remaining = {
        (spec, k, party)
        for spec in inputs
        for k in range(50, 501)
        for party in (False, True)
    }
    totals = {spec: 0 for spec in inputs}
    raw = source.read_bytes()
    for row in json.loads(raw):
        spec, k, party = row["spec"], row["k"], row["party"]
        key = spec, k, party
        if (
            type(spec) is not int
            or type(k) is not int
            or type(party) is not bool
            or key not in remaining
        ):
            raise ValueError("Invalid or repeated workload")
        remaining.remove(key)
        power, _, crit, vers = inputs[spec]
        haste = Fraction(k, 100)
        p = row["factors"]
        if (
            p["power"] != power
            or p["haste"] != float(haste)
            or abs(p["crit"] - float(crit)) > 1e-12
            or abs(p["vers"] - float(vers)) > 1e-12
        ):
            raise ValueError("Changed ratings")
        result = replay(spellbook[str(spec)], (power, haste, crit, vers), party)
        if mismatch := differences(result, row["trial"]):
            raise ValueError(f"{key} did not match for {mismatch}")
        totals[spec] += 1
        if totals[spec] == 902:
            print(spec, totals[spec], "matched", flush=True)
    if remaining:
        raise ValueError("Incomplete haste coverage")
    proof = {
        "matched": sum(totals.values()),
        "bySpec": totals,
        "sha256": hashlib.sha256(raw).hexdigest(),
    }
    (folder / "healer-sweep-check.json").write_text(json.dumps(proof, indent=2) + "\n")
    print("PASS", proof["matched"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    sweep(parser.parse_args().folder)
