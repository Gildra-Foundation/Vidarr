"""Sample aggregate Linux RSS of the picker process and its descendants."""

import json
from pathlib import Path
import resource
import subprocess
import sys
import time

import psutil


def main(args):
    out = Path(args[1]).resolve()
    if out.exists():
        raise ValueError("fresh output required")
    start = time.perf_counter()
    high = 0
    with out.with_suffix(".log").open("x") as log, subprocess.Popen(
        [sys.executable, "-u", "-m", "retail_search.fury81_picker", *args],
        stdout=log,
        stderr=subprocess.STDOUT,
    ) as proc:
        root = psutil.Process(proc.pid)
        while proc.poll() is None:
            try:
                rss = sum(
                    p.memory_info().rss for p in (root, *root.children(recursive=True))
                )
                high = max(high, rss)
            except psutil.NoSuchProcess:
                pass
            time.sleep(0.025)
        if proc.returncode:
            raise SystemExit(f"picker failed, see {log.name}")
    seconds = time.perf_counter() - start
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    data = json.loads((out / "stages.json").read_bytes())
    data.update(total_s=seconds, cpu_s=usage.ru_utime + usage.ru_stime, peak_rss=high)
    (out / "measurement.json").write_text(json.dumps(data))
    print(data)


if __name__ == "__main__":
    main(sys.argv[1:])
