"""Compile one source mutation per executable, without other crate modules."""

import csv
from pathlib import Path
import re
import subprocess
import sys
import tempfile

CASES = [
    ("zero", "if limit == 0", "if false"),
    ("early_limit", "row.len() > limit", "row.len() >= limit"),
    ("first_only", "keys.iter().enumerate()", "keys.iter().take(1).enumerate()"),
    ("wrong_index", "index,\n                len:", "index: 0,\n                len:"),
    (
        "skip_empty",
        "ranges.push(start..end);",
        "if !keys[start].is_empty() { ranges.push(start..end); }",
    ),
    ("few_lists", ".take(MAX_LISTS)", ".take(MAX_LISTS - 1)"),
    ("many_lists", ".take(MAX_LISTS)", ".take(MAX_LISTS + 1)"),
    ("extra_key", "seen.len() == limit", "seen.len() > limit"),
    ("partial_row", "break 'window;", "break;"),
    ("omit_key", "seen.insert(pos, key);", "let _ = pos;"),
    ("no_baseline", "1 + seen.len()", "seen.len()"),
    ("charge_twice", "1 + seen.len()", "2 + seen.len()"),
    ("no_suffix", "let rest = plans[next]", "let rest = plans[n]"),
    ("reverse_tie", "(evaluations, batches) <= best", "(evaluations, batches) < best"),
    ("ignore_batch_tie", "(evaluations, batches) <= best", "evaluations <= best.0"),
    ("greedy", "(evaluations, batches) <= best", "true"),
    ("trim", "ranges.push(start..end);", "ranges.push(start..end - 1);"),
]

SOURCE = Path("selection/partition.rs").read_text()
production, tests = SOURCE.split("#[cfg(test)]")
names = {"tests::" + name for name in re.findall(r"#\[test\]\s+fn (\w+)\(", tests)}
if len(names) != 5:
    raise ValueError(names)


def run(folder, code):
    src = folder / "partition.rs"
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
