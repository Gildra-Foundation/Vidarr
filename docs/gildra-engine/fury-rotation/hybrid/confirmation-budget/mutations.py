"""Compile one source mutation per executable, without other crate modules."""

import csv
from pathlib import Path
import re
import subprocess
import sys
import tempfile

CASES = [
    ("one_group", "groups < 2", "groups < 1"),
    ("zero_width", "width <= 0.", "width < 0."),
    ("negative_lead", "lead < 0.", "false"),
    ("negative_se", "se < 0.", "false"),
    ("bad_width", "!width.is_finite()", "false"),
    ("bad_bound", "if !bound.is_finite()", "if false"),
    ("use_full_width", "width / std::f64::consts::SQRT_2", "width"),
    ("wrong_scaling", "width / std::f64::consts::SQRT_2", "width / 2."),
    ("tie", "lead <= short", "lead < short"),
    ("threshold", "lead <= bound", "lead < bound"),
    ("overwrite", "factor.max(2)", "2"),
    ("first_only", "in margins {", "in margins.into_iter().take(1) {"),
    ("ignore_tail", "factor = 4;", "factor = 4; break;"),
    ("free_first", "factor = 0;", "factor = 2;"),
    ("wrap", "groups.checked_mul(factor)", "Some(groups.wrapping_mul(factor))"),
    ("wrong_units", "width * se", "width + se"),
]

SOURCE = Path("selection/precision.rs").read_text()
production, tests = SOURCE.split("#[cfg(test)]")
names = {"tests::" + name for name in re.findall(r"#\[test\]\s+fn (\w+)\(", tests)}
if len(names) != 3:
    raise ValueError(names)


def run(folder, code):
    src = folder / "precision.rs"
    src.write_text(code)
    exe = folder / "tests"
    subprocess.run(
        ["rustc", "--edition=2021", "--test", "-A", "warnings", src, "-o", exe],
        check=True,
        timeout=60,
    )
    p = subprocess.run(
        [exe, "--test-threads=1"], capture_output=True, text=True, timeout=30
    )
    observed = re.findall(r"^test (\S+) \.\.\. (ok|FAILED)$", p.stdout, re.M)
    failed = sorted(name for name, result in observed if result == "FAILED")
    if (
        len(observed) != len(names)
        or {n for n, _ in observed} != names
        or p.returncode != (101 if failed else 0)
    ):
        raise RuntimeError((p.returncode, p.stdout, p.stderr))
    return p.returncode, len(observed), " ".join(failed)


writer = csv.writer(sys.stdout, lineterminator="\n")
writer.writerow("mutation before after status exit tests failures".split())
survived = []
with tempfile.TemporaryDirectory() as tmp:
    for label, old, new in [("baseline", "", ""), *CASES, ("restored", "", "")]:
        code = SOURCE
        if old:
            if production.count(old) != 1:
                raise ValueError(old)
            code = production.replace(old, new) + "#[cfg(test)]" + tests
        result = run(Path(tmp), code)
        if not old and result[0]:
            raise RuntimeError(result)
        if old and not result[0]:
            survived.append(label)
        status = "clean" if not old else "killed" if result[0] else "survived"
        writer.writerow(
            (label, old.replace("\n", "\\n"), new.replace("\n", "\\n"), status, *result)
        )
if survived:
    raise ValueError(survived)
