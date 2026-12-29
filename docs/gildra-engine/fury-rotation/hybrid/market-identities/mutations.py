"""One independent source substitution per Cargo run. Keep both controls."""

import csv
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

EDITS = [
    (
        "partials",
        "catalog",
        "Self::SUPPORTED\n            .into_iter()",
        "Self::ALL\n            .into_iter()",
    ),
    ("lose_level", "catalog", "w.level() == level", "true"),
    ("lower_only", "catalog", "self.index() % RACES.len()", "self.index() % 3"),
    ("wrong_side", "catalog", '("tauren", 6, 1)', '("tauren", 6, 2)'),
    ("wrong_id", "catalog", '("worgen", 22, 2)', '("worgen", 21, 2)'),
    (
        "highmountain",
        "catalog",
        '("highmountain_tauren", 28, 1)',
        '("highmountain_tauren", 6, 1)',
    ),
    ("one_panda", "catalog", "[24., 25., 26.]", "[24., 24., 24.]"),
    (
        "wrong_faction",
        "catalog",
        "check(race.into(), side.into(), wearer)",
        "check(race.into(), 0., wearer)",
    ),
    ("race_bypass", "catalog", "if unrestricted {", "if true {"),
    ("always_common", "catalog", "decisions.iter().all(|d| *d == first)", "true"),
    (
        "truncate",
        "intake",
        "let active = Wearer::SUPPORTED",
        "let active = Wearer::ALL",
    ),
    ("shared_counts", "intake", "1 << wearer.index()", "1 << (wearer.index() % 4)"),
    ("wrong_allocation", "intake", "let level = wearer.level();", "let level = 90;"),
    (
        "zero_inputs",
        "intake",
        "audit.distinct_inputs += 1;",
        "audit.distinct_inputs += 0;",
    ),
    ("lost_mark", "intake", "c.seen |= bit;", "c.seen |= 0;"),
]


def run(root):
    crate = root / "standalone/retail-market"
    shutil.copytree("src", crate / "src")
    for filename in ["Cargo.toml", "Cargo.lock", "captures.json"]:
        shutil.copy(filename, crate)
    (crate / "data").symlink_to(Path("data").resolve())
    for name in (
        "apps",
        "packages",
        "standalone/fury-poc",
        "standalone/retail-formulas",
    ):
        (root / name).symlink_to((Path("../..") / name).resolve())
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow("case source before after exit status tests failed".split())
    expected = None
    survivors = []
    for case, module, old, new in [
        ("baseline", "", "", ""),
        *EDITS,
        ("restored", "", "", ""),
    ]:
        if module:
            target = crate / "src" / f"{module}.rs"
            original = target.read_text()
            production, tests = original.split("#[cfg(test)]", 1)
            if production.count(old) != 1:
                raise ValueError(f"{case}: nonunique site")
            target.write_text(production.replace(old, new) + "#[cfg(test)]" + tests)
        p = subprocess.run(
            [
                "cargo",
                "test",
                "--locked",
                "--offline",
                "--lib",
                "identities::",
                "--",
                "--test-threads=1",
            ],
            cwd=crate,
            capture_output=True,
            text=True,
            timeout=300,
        )
        if module:
            target.write_text(original)
        tests = dict(
            re.findall(
                r"^test ((?:intake|catalog)::identities::\w+) \.\.\. (ok|FAILED)$",
                p.stdout,
                re.M,
            )
        )
        failures = sorted(t for t, value in tests.items() if value == "FAILED")
        if expected is None:
            expected = tests.keys()
        if (
            len(tests) != 4
            or tests.keys() != expected
            or p.returncode != (101 if failures else 0)
            or (not module and failures)
        ):
            raise RuntimeError(p.stdout + p.stderr)
        if module and not failures:
            survivors.append(case)
        verdict = "killed" if failures else ("survived" if module else "clean")
        writer.writerow(
            (
                case,
                module,
                old,
                new,
                p.returncode,
                verdict,
                len(tests),
                " ".join(failures),
            )
        )
        sys.stdout.flush()
    if survivors:
        raise ValueError(survivors)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        run(Path(work))
