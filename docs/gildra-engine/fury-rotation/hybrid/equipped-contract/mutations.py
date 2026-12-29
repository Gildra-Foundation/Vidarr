"""Recompile each mutation independently in a disposable retail-market crate."""

import csv
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


gate = "plan.check_equipment(requests.iter().map(|r| (r.wearer(), r.changed())))?;"
index = "self.profile_pattern[i % self.profile_pattern.len()]"
length = "supplied.len() != self.profiles"
edits = [
    ("skip_gate", "equipment", gate, ""),
    ("lost_change", "equipment", "r.changed()", "false"),
    ("lost_wearer", "equipment", "r.wearer()", "Wearer::Dwarf90"),
    ("extra_profiles", "reservations", length, "supplied.len() < self.profiles"),
    ("missing_profiles", "reservations", length, "supplied.len() > self.profiles"),
    ("wrong_order", "reservations", index, "self.profile_pattern[0]"),
    ("ignore_flags", "reservations", index + " == entry", index + ".0 == entry.0"),
    ("ignore_wearer", "reservations", index + " == entry", index + ".1 == entry.1"),
    ("first_flag", "reservations", "|flags| flags[i]", "|flags| flags[0]"),
    (
        "jobs_as_profiles",
        "reservations",
        "profiles,\n            profile_pattern:",
        "profiles: jobs.len(),\n            profile_pattern:",
    ),
]


def test(crate):
    run = subprocess.run(
        [
            "cargo", "test", "--offline", "--locked", "--lib",
            "equipment::contract::", "--", "--test-threads=1",
        ],
        cwd=crate, capture_output=True, text=True, timeout=300,
    )
    tests = dict(re.findall(
        r"^test equipment::contract::(\w+) \.\.\. (ok|FAILED)$", run.stdout, re.M
    ))
    failures = sorted(t for t, status in tests.items() if status == "FAILED")
    if len(tests) != 3 or run.returncode != (101 if failures else 0):
        raise RuntimeError(run.stdout + run.stderr)
    return run.returncode, tests.keys(), failures


def report(crate):
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(("case", "module", "before", "after", "exit", "status", "tests", "failed"))
    expected = None
    survivors = []
    for name, module, old, new in [("baseline", "", "", ""), *edits, ("restored", "", "", "")]:
        if module:
            path = crate / "src" / f"{module}.rs"
            original = path.read_text()
            code, tests = original.split("#[cfg(test)]", 1)
            if code.count(old) != 1:
                raise ValueError(f"{name}: ambiguous edit")
            path.write_text(code.replace(old, new) + "#[cfg(test)]" + tests)
        status, names, failed = test(crate)
        if module:
            path.write_text(original)
        if expected is None:
            expected = names
        if names != expected or (not module and failed):
            raise ValueError(f"{name}: changed tests or failed control {failed}")
        if module and not failed:
            survivors.append(name)
        verdict = "killed" if failed else ("survived" if module else "clean")
        writer.writerow((name, module, old, new, status, verdict, len(names), " ".join(failed)))
        sys.stdout.flush()
    if survivors:
        raise ValueError(survivors)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        crate = root / "standalone/retail-market"
        shutil.copytree("src", crate / "src")
        for file in ("Cargo.toml", "Cargo.lock", "captures.json"):
            shutil.copy(file, crate)
        (crate / "data").symlink_to(Path("data").resolve())
        for link in ("apps", "packages", "standalone/retail-formulas", "standalone/fury-poc"):
            (root / link).symlink_to((Path("../..") / link).resolve())
        report(crate)
