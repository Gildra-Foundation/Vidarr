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
        "owned_cap",
        "catalog",
        "self.collect_with(realm, None",
        "self.collect_with(realm, Some(12_500_000)",
    ),
    (
        "purchase_free",
        "catalog",
        "self.collect_with(realm, Some(budget)",
        "self.collect_with(realm, None",
    ),
    ("bid_required", "catalog", "(Some(_), None) =>", "(_, None) =>"),
    ("budget_edge", "catalog", "price > budget", "price >= budget"),
    ("pet_allowed", "catalog", "_ if a.item.is_pet()", "_ if false"),
    (
        "lost_supplement",
        "equipment",
        'Err("level_unknown") => resolve',
        'Err("never") => resolve',
    ),
    (
        "wrong_asset",
        "levels",
        'dir.join("owned-levels.json.gz")',
        'dir.join("levels.json.gz")',
    ),
    (
        "lost_damage",
        "equipment",
        "                dps,",
        "                dps: f64::from(min + max) / (2. * speed),",
    ),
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
                "owned_price::",
                "--",
                "--skip",
                "levels::owned_price::",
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
                r"^test ((?:equipment|catalog)::owned_price::\w+) \.\.\. (ok|FAILED)$",
                p.stdout,
                re.M,
            )
        )
        failures = sorted(t for t, value in tests.items() if value == "FAILED")
        if expected is None:
            expected = tests.keys()
        if (
            len(tests) != 2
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
