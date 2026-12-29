"""Measure the two release tests separately. The executable must be built first."""

import os
from pathlib import Path
import subprocess
import sys
import time

binary, out = Path(sys.argv[1]).resolve(), Path(sys.argv[2])
print("test\twall_s\tuser_s\tsystem_s\tpeak_rss_kib")
for test, env, name in [
    ("score_every_legal_path", "VIDARR_PATH_SCORES", "scores.tsv"),
    (
        "paired_talent_changes_reproduce_across_worker_counts",
        "VIDARR_PATH_PAIRS",
        "pairs.tsv",
    ),
]:
    dest = out / name
    start = time.monotonic()
    child = subprocess.Popen(
        [binary, "--nocapture", "--exact", test],
        env={**os.environ, env: str(dest)},
        stdout=sys.stderr,
    )
    _, status, usage = os.wait4(child.pid, 0)
    elapsed = time.monotonic() - start
    child.returncode = os.waitstatus_to_exitcode(status)
    if (
        child.returncode
        or dest.read_bytes() != Path(__file__).with_name(name).read_bytes()
    ):
        raise SystemExit(f"{test} failed or changed the report")
    print(
        test,
        f"{elapsed:.3f}",
        f"{usage.ru_utime:.3f}",
        f"{usage.ru_stime:.3f}",
        usage.ru_maxrss,
        sep="\t",
    )
