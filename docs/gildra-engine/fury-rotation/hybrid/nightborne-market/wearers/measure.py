"""Measure the raw admission pass including decision hashes for every wearer."""

import csv
import os
from pathlib import Path
import subprocess as sp
import sys
import time

NAME = "reservations::tests::raw_caps_cover_every_supported_identity_and_unrelated_gear"


def measure(exe, out):
    with (out / "pass.log").open("wb") as stream:
        start = time.perf_counter()
        with sp.Popen([exe, "--exact", NAME, "--nocapture"], stdout=stream) as child:
            _, status, usage = os.wait4(child.pid, 0)
            child.returncode = os.waitstatus_to_exitcode(status)
        elapsed = time.perf_counter() - start
    if (
        child.returncode
        or "test result: ok. 1 passed;" not in (out / "pass.log").read_text()
    ):
        raise ValueError("the complete pass did not finish")
    with (out / "time.csv").open("w") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow("wall_s user_s sys_s rss_kib".split())
        writer.writerow(
            [
                f"{elapsed:.6f}",
                f"{usage.ru_utime:.6f}",
                f"{usage.ru_stime:.6f}",
                usage.ru_maxrss,
            ]
        )


if __name__ == "__main__":
    measure(Path(sys.argv[1]).resolve(), Path(sys.argv[2]))
