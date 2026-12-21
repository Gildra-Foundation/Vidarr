"""Combine complete health-control runs and export matching DPS trial fingerprints."""
import argparse
import json
from pathlib import Path

from market_jobs import demos
from native_regen import REVISIONS
from verify_dev_gear import require


def export(reports):
    keys, covered, excluded, rows = set(), set(), set(), []
    specs = set(demos())
    for report in reports:
        require(all(report.get(k)==v for k,v in REVISIONS.items()), "Wrong health measurement revisions")
        for r in report["rows"]:
            key = r["spec"], r["id"], r["slot"]
            require(key not in keys and key[0] in specs, "Invalid or duplicate measurement")
            keys.add(key)
            ref = r["reference"]
            require(r["starts"] == 750 and ref["starts"] == 32 and
                    all(type(n) is int and n >= 0 for n in (r["losses"],ref["losses"])) and
                    r["direct"] == r["probe"], "Incomplete health measurements")
            if r["losses"]:
                excluded.add(r["spec"])
                continue
            covered.add(r["spec"])
            rows.append([*key, r["item"], r["trial"], r["row"], r["direct"]])
    require(excluded=={"warlock-destruction"} and covered==specs-excluded, "Changed health control population")
    shoulders = {(spec, ident, "shoulders") for spec in ("paladin-retribution", "warrior-fury")
                 for ident in (6461, 7684, 9476)}
    require(shoulders <= {tuple(row[:3]) for row in rows}, "Missing Highlander controls")
    require(len(keys) == 119 and len(rows) == 109 and len({r[1] for r in rows}) == 18,
            "Incomplete health measurement domain")
    return dict(**REVISIONS, rows=sorted(rows))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", type=Path, nargs="+")
    result = export([json.loads(f.read_bytes()) for f in parser.parse_args().reports])
    print(json.dumps(result, separators=(",",":")))
