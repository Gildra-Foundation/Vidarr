"""Measure a fresh process in an empty directory on Linux using wait4."""

from hashlib import sha256
import os
import subprocess
from tempfile import TemporaryDirectory
from time import perf_counter


def measure(command, output):
    with TemporaryDirectory() as work, output.open("xb") as results:
        start = perf_counter()
        with subprocess.Popen(command, cwd=work, stdout=results) as proc:
            _, status, usage = os.wait4(proc.pid, 0)
            proc.returncode = os.waitstatus_to_exitcode(status)
            elapsed = perf_counter() - start
            if proc.returncode:
                raise subprocess.CalledProcessError(proc.returncode, command)
    return dict(
        file=output.name,
        seconds=f"{elapsed:.6f}",
        max_rss_kib=usage.ru_maxrss,
        sha256=sha256(output.read_bytes()).hexdigest(),
    )
