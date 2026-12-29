"""Measure serial raw market preparation for 36 or 40 views with the same library."""

import csv
from hashlib import sha256
import os
from pathlib import Path
import re
import subprocess as sp
import sys
import tempfile
from time import perf_counter

BASE = Path(__file__).resolve().parent.parent


def compile_meter(lib, src, n):
    code = (BASE / "independent-bounds/probe.rs").read_text()
    code = re.sub(r"\b16\b", str(n), code).replace(
        "jobs.len(), 224", f"jobs.len(), {14*n}"
    )
    if n == 36:
        code = code.replace(
            "let wearers = Wearer::SUPPORTED;",
            """let wearers: [Wearer; 36] = Wearer::SUPPORTED.into_iter()
            .filter(|w| !matches!(w.race(), "dark_iron_dwarf" | "maghar_orc"))
            .collect::<Vec<_>>().try_into().unwrap();""",
        )
    source = src / f"meter{n}.rs"
    exe = source.with_suffix("")
    source.write_text(code)
    deps = [f"-Ldependency={d}" for d in sorted(lib.glob("build/*/*/out"))]
    sp.run(
        [
            "rustc",
            "-O",
            "--edition=2021",
            "--extern",
            f"retail_market={lib}/libretail_market.rlib",
            *deps,
            source,
            "-o",
            exe,
        ],
        check=True,
    )
    return exe


def run(exe, args, target, n):
    with tempfile.TemporaryFile() as output, tempfile.TemporaryFile() as err:
        start = perf_counter()
        with sp.Popen([exe, *args], stdout=output, stderr=err) as proc:
            _, status, usage = os.wait4(proc.pid, 0)
            proc.returncode = os.waitstatus_to_exitcode(status)
        elapsed = perf_counter() - start
        err.seek(0)
        timing, *limits = err.read().decode().splitlines()
        if proc.returncode != 0 or not timing.startswith("ns_per_plan="):
            raise RuntimeError([timing, *limits])
        output.seek(0)
        data = output.read()
    prefix = "" if n == 40 else "previous-"
    for name, payload in [
        ("allocations.csv", data),
        ("limits.txt", ("\n".join(limits) + "\n").encode()),
    ]:
        path = target / (prefix + name)
        if path.exists() and path.read_bytes() != payload:
            raise ValueError(f"{path} changed")
        path.write_bytes(payload)
    return [
        n,
        f"{elapsed:.9f}",
        f"{usage.ru_utime:.6f}",
        f"{usage.ru_stime:.6f}",
        usage.ru_maxrss,
        int(timing.split("=")[1]),
        sha256(data).hexdigest(),
    ]


def measure(lib, target):
    target.mkdir()
    with (BASE / "racial-haste-market/views.csv").open() as fp:
        args = list(
            dict.fromkeys(f'{x["snapshot"]}/{x["realm"]}' for x in csv.DictReader(fp))
        )
    with tempfile.TemporaryDirectory() as work, (target / "time.csv").open(
        "x"
    ) as stream:
        probes = {n: compile_meter(lib, Path(work), n) for n in (36, 40)}
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(
            "trial views wall_s user_s sys_s rss_kib ns_per_plan digest".split()
        )
        for trial in range(3):
            for n in ((36, 40) if trial % 2 == 0 else (40, 36)):
                writer.writerow([trial, *run(probes[n], args, target, n)])
                stream.flush()


if __name__ == "__main__":
    measure(Path(sys.argv[1]).resolve(), Path(sys.argv[2]))
