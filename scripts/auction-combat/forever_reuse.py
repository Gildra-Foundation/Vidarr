"""Measure private cold, cached, changed-budget and refreshed-market searches."""
import argparse
import gzip
import json
from pathlib import Path
import resource
import time

from fight_overlap import Ledger
from forever_control import MarketCatalog, PrivateCache, demos, digest, pin_catalog, require_library, trial


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary",type=Path)
    parser.add_argument("database",type=Path)
    parser.add_argument("snapshots",type=Path,nargs=2)
    parser.add_argument("--empty-neck",action="store_true")
    parser.add_argument("--isolated",action="store_true",help="Run each case with a clean cache for parity")
    args = parser.parse_args()
    require_library()
    profile = demos()["warrior-fury"]
    if args.empty_neck:
        profile["raid"]["parties"][0]["players"][0]["equipment"]["items"][1] = {}
    args.mode, args.enhanced, args.slots = "quick", False, None
    catalog = MarketCatalog.load(args.database)
    cache, ledger = PrivateCache(), Ledger()
    with pin_catalog(catalog):
        for index,path in enumerate(args.snapshots):
            with gzip.open(path) as stream:
                snapshot = json.load(stream)
            args.encoded = json.dumps(snapshot, separators=(",", ":")).encode()
            cases = [("refresh",10000)] if index else [("cold",10000),("repeat",10000),("budget",100)]
            for label,args.gold in cases:
                ledger.reset_counts()
                start = time.process_time()
                row = trial(args, profile, catalog, snapshot, PrivateCache() if args.isolated else cache, ledger=ledger)
                row["clientCpu"] = time.process_time()-start
                row["peakKiB"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
                row["enginePeakKiB"] = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
                if row["allFights"] != ledger.fights:
                    raise ValueError("Incomplete observation")
                print(json.dumps(dict(case=label,market=digest(snapshot),gold=args.gold,
                                      actual=ledger.report(),**row),allow_nan=False),flush=True)


if __name__=="__main__":
    main()
