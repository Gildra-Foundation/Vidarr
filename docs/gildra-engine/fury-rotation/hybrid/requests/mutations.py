"""Run PYTHONPATH=. python3 -B path/to/mutations.py from standalone/retail-formulas."""

import csv
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from mutate_fury import ROOT, classify, replace

REQUESTS = "selection/requests.rs"
PARALLEL = "markov/parallel.rs"
CHANGES = [
    ("zero", REQUESTS, "if max_resident == 0", "if max_resident > 0"),
    ("resident", REQUESTS, ".min(max_resident)", ""),
    ("extra", REQUESTS, "lane < budget % n", "lane <= budget % n"),
    ("lost_share", REQUESTS, "budget / n +", "budget / n + 0 *"),
    ("cpu_cap", REQUESTS, "parallel::with_budget(share,", "parallel::with_budget(8,"),
    (
        "reverse",
        REQUESTS,
        "for result in batch {",
        "for result in batch.into_iter().rev() {",
    ),
    ("error_id", REQUESTS, "index: start,", "index: start + 1,"),
    ("reducer", REQUESTS, "with_budget(1, || reduce", "with_budget(2, || reduce"),
    ("oversubscribe", PARALLEL, "requested.min(LIMIT.get())", "requested"),
    ("leak", PARALLEL, "LIMIT.set(self.0)", "LIMIT.set(1)"),
]
FILTERS = ("markov::parallel::", "selection::requests::")


def run(folder):
    for file in (
        REQUESTS,
        PARALLEL,
        "markov/parallel/properties.rs",
        "markov/sample.rs",
    ):
        (folder / file).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / file, folder / file)
    (folder / "runner.rs").write_text(
        "mod markov {pub mod parallel; pub mod sample;} mod selection {pub mod requests;}"
    )
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow("mutation source before after exit status tests failed".split())
    baseline = None
    for name, file, old, new in [
        ("baseline", "", "", ""),
        *CHANGES,
        ("restored", "", "", ""),
    ]:
        if file:
            source = (ROOT / file).read_text()
            (folder / file).write_text(replace(source, old, new))
        subprocess.run(
            ["rustc", "--edition=2021", "--test", "runner.rs", "-o", "trial"],
            cwd=folder,
            check=True,
            timeout=60,
        )
        result = subprocess.run(
            ["./trial", "--test-threads=1", *FILTERS],
            cwd=folder,
            capture_output=True,
            text=True,
            timeout=30,
        )
        if file:
            (folder / file).write_text(source)
        state, tests = classify(result.returncode, result.stdout, baseline, FILTERS)
        if name == "restored" and state == "survived":
            state = "clean"
        failed = sorted(k for k, v in tests.items() if v == "FAILED")
        writer.writerow(
            (
                name,
                file,
                old,
                new,
                result.returncode,
                state,
                len(tests),
                ",".join(failed),
            )
        )
        sys.stdout.flush()
        if state != ("killed" if file else "clean"):
            raise RuntimeError(result.stdout)
        if baseline is None:
            baseline = tests


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        run(Path(work))
