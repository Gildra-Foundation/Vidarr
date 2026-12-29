"""Measure the pinned 14-realm import in fresh Linux processes, not the build."""

import json
import os
import subprocess
import time

command = "cargo test --release --no-run --locked --offline --lib --message-format=json"
log = subprocess.check_output(command.split(), text=True)
(binary,) = [
    row["executable"]
    for row in map(json.loads, log.splitlines())
    if row.get("executable")
]
test = "snapshot::tests::replay_every_pinned_realm_without_filtering"
print("run,wall_ms,cpu_ms,peak_rss_kib")
for i in range(1, 6):
    start = time.monotonic_ns()
    pid = os.posix_spawn(
        binary,
        [binary, "--exact", test, "--test-threads=1"],
        os.environ,
        file_actions=[(os.POSIX_SPAWN_OPEN, 1, os.devnull, os.O_WRONLY, 0)],
    )
    _, status, usage = os.wait4(pid, 0)
    wall = (time.monotonic_ns() - start) / 1e6
    if status:
        raise RuntimeError(status)
    print(
        f"{i},{wall:.3f},{1000*(usage.ru_utime+usage.ru_stime):.3f},{usage.ru_maxrss}"
    )
