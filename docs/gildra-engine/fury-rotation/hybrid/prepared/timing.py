"""Fresh Linux process for each pair of captures and four profiles."""

import json, os, subprocess, sys, tempfile, time
from pathlib import Path
from hashlib import sha256

messages = subprocess.check_output(
    "cargo test --release --no-run --locked --offline --lib --message-format=json".split(),
    text=True,
)
(exe,) = [
    r["executable"]
    for r in map(json.loads, messages.splitlines())
    if r.get("executable")
]
target = Path(sys.argv[1])
reference = None
print("run,mode,wall_ms,cpu_ms,rss_kib,batch_sha256")
for run in range(3):
    modes = ["reused", "independent"]
    for mode in (modes if run % 2 == 0 else reversed(modes)):
        name = f"prepared::tests::raw_{mode}_parallel"
        with tempfile.TemporaryFile() as output:
            start = time.monotonic_ns()
            with subprocess.Popen(
                [exe, "--exact", name, "--nocapture", "--test-threads=1"], stdout=output
            ) as p:
                _, status, cost = os.wait4(p.pid, 0)
                p.returncode = os.waitstatus_to_exitcode(status)
            elapsed = (time.monotonic_ns() - start) / 1e6
            output.seek(0)
            raw = output.read().decode().replace(f"test {name} ... ", "")
            rows = [r for r in raw.splitlines() if r.startswith("batch ")]
            if p.returncode or len(rows) != 8:
                raise RuntimeError(raw)
            text = "\n".join(rows) + "\n"
            if reference is None:
                reference = text
                target.write_text(text)
            if text != reference:
                raise ValueError(f"{run} {mode} different output")
            cpu = (cost.ru_utime + cost.ru_stime) * 1000
            print(
                f"{run+1},{mode},{elapsed:.3f},{cpu:.3f},{cost.ru_maxrss},{sha256(text.encode()).hexdigest()}",
                flush=True,
            )
