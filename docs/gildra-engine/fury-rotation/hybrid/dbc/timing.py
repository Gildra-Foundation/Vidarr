"""Time a fresh Linux process loading the tables plus 12 item resolutions."""

import json
import os
import subprocess
import time

build = "cargo test --release --no-run --locked --offline --lib --message-format=json"
messages = subprocess.check_output(build.split(), text=True).splitlines()
(exe,) = [row["executable"] for row in map(json.loads, messages) if row.get("executable")]
test = "dbc::tests::plate_crafted_ratings_weapon_and_effect_descriptors"
names = subprocess.check_output([exe, "--list"], text=True).splitlines()
if f"{test}: test" not in names:
    raise RuntimeError("benchmark test missing")
print("run,wall_ms,cpu_ms,peak_rss_kib")
for i in range(1, 6):
    start = time.monotonic_ns()
    pid = os.posix_spawn(
        exe,
        [exe, "--exact", test, "--test-threads=1"],
        os.environ,
        file_actions=[(os.POSIX_SPAWN_OPEN, 1, os.devnull, os.O_WRONLY, 0)],
    )
    _, status, usage = os.wait4(pid, 0)
    elapsed = (time.monotonic_ns() - start) / 1e6
    if status:
        raise RuntimeError(status)
    cpu = 1000 * (usage.ru_utime + usage.ru_stime)
    print(f"{i},{elapsed:.3f},{cpu:.3f},{usage.ru_maxrss}")
