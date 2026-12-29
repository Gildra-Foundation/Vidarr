"""Compile isolated versions of the timer law with the same three equation tests."""

from pathlib import Path
import csv
import subprocess as sp
import sys
import tempfile
import re

HERE = Path(__file__).resolve().parent
EDITS = [
    ("timer_zero", "remaining > 0", "remaining >= 0"),
    ("ignore_haste", "self.gcd_us[usize::from(up)]", "self.gcd_us[0]"),
    ("active_time", "duration.min(gcd)", "gcd"),
    ("white_up", "mass * active", "mass * gcd"),
    ("add_prob", "weight * p", "weight + p"),
    ("merge", "next[i].1 += mass", "next[i].1 = mass"),
    ("bt_phase", "phase == 0", "phase == 1"),
    ("crit", "self.extension_us[i]", "self.extension_us[0]"),
    ("no_extension", "remaining + extra", "remaining"),
    (
        "create_on_fail",
        "remaining + extra } else { 0",
        "remaining + extra } else { extra",
    ),
    ("wrong_reset", "self.rampage_duration_us, q", "self.bt_duration_us, q"),
    ("no_refresh", "self.rampage_duration_us, q", "remaining, q"),
    ("extension_guard", ">= 3 * self.gcd_us", "> 3 * self.gcd_us"),
    ("no_convergence", "for _ in 0..128", "for _ in 0..1"),
    ("early_exit", "if residual <= TOL", "if true"),
    ("gain_down", "down * self.white_rage[0]", "0."),
    ("gain_up", "up * self.white_rage[1]", "up * self.white_rage[0]"),
    ("no_displacement", "self.net_cost + self.rb_rage", "self.net_cost"),
    ("lost_generator", "2. * self.rb_rage", "self.rb_rage"),
    ("low_cap", ".min(1.);", ".min(0.9);"),
]


def run(work):
    (lib,) = list((work / "target/release").rglob("libretail_formulas-*.rlib"))
    body = Path("../retail-formulas/fury/static_priority/enrage.rs").read_text()
    cycle = body.split("impl Fury {")[0].split("use super::*;", 1)[1]
    tests = body[
        body.index("    const BASE: EnrageCycle") : body.index(
            "    fn score_reconstructs"
        )
    ].rsplit("#[test]", 1)[0]
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow("label old new status failures".split())
    with tempfile.TemporaryDirectory() as folder:
        src = Path(folder) / "edits.rs"
        modules = [
            "use retail_formulas::{fury::analytical::Failure,markov::{self,Outcome}};"
        ]
        runs = [("baseline", "", ""), *EDITS, ("restored", "", "")]
        for label, old, new in runs:
            if old and cycle.count(old) != 1:
                raise ValueError((label, cycle.count(old)))
            modules.append(
                "mod "
                + label
                + " { use super::*;\n"
                + cycle.replace(old, new)
                + tests
                + "\n}"
            )
        src.write_text("\n".join(modules))
        exe = Path(folder) / "check"
        sp.run(
            [
                "rustc",
                "--edition=2021",
                "-A",
                "warnings",
                "--test",
                src,
                "--extern",
                f"retail_formulas={lib}",
                "-o",
                exe,
            ],
            check=True,
        )
        for label, old, new in runs:
            p = sp.run(
                [exe, label + "::", "--test-threads=1"],
                timeout=30,
                text=True,
                capture_output=True,
            )
            states = re.findall(
                r"^test " + label + r"::(\S+) \.\.\. (ok|FAILED)$", p.stdout, re.M
            )
            failed = [x for x, v in states if v == "FAILED"]
            if (
                len(states) != 3
                or p.returncode != (101 if failed else 0)
                or (not old and failed)
            ):
                raise ValueError((label, p.stdout))
            writer.writerow(
                [
                    label,
                    old,
                    new,
                    "caught" if failed else "survived" if old else "pass",
                    " ".join(failed),
                ]
            )


if __name__ == "__main__":
    run(Path(sys.argv[1]))
