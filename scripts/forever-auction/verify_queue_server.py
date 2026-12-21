"""Loopback-only queue for browser checks. Run without a combat consumer."""

import argparse
import signal
import time
from http.server import ThreadingHTTPServer
from tempfile import TemporaryDirectory

from live_market import LiveMarket
from market_jobs import Jobs, demos
from player_gear import PlayerGear
from serve_market import Handler
from variants import MarketCatalog
from verify_dev_gear import read, session


def serve(database, revision):
    def terminate(_signal, _frame):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, terminate)
    with (
        TemporaryDirectory() as state,
        ThreadingHTTPServer(("127.0.0.1", 51964), Handler) as server,
    ):
        server.catalog = MarketCatalog.load(database)
        server.profiles = [
            {"id": key, "faction": PlayerGear(profile, server.catalog).faction}
            for key, profile in demos().items()
        ]
        server.jobs = Jobs(state, revision)
        server.jobs.initialize()
        server.market = LiveMarket(state)
        # Reuse the public house directory. All writes below are local.
        server.market.directory = {row["id"]: row for row in read(session())["houses"]}
        server.market.directory_expires = time.time() + 1800
        print("READY", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--revision", required=True)
    args = parser.parse_args()
    serve(args.database, args.revision)
