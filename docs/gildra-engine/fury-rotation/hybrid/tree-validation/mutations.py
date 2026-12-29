"""Compile bounded-tree mutations in isolation, using the original independent corpus."""

import csv
from pathlib import Path
import shutil
import sys
import tempfile
import mutate_fury as m

path = "fury/tree.rs"
mutations = [
    ("max_level", path, "level >= *min", "90 >= *min"),
    ("tier_start", path, "level >= *min", "level > *min"),
    ("class_cap", path, "(extra + 1) / 3", "(extra + 2) / 3"),
    ("hero_cap", path, "10 + extra / 3", "11 + extra / 3"),
    ("class", path, "class > limit.class", "false"),
    ("spec", path, "spec > limit.spec", "false"),
    ("hero", path, "hero_points > limit.hero", "false"),
    ("missing_grant", path, "RULES[i].free && ranks[i] == 0", "false"),
    ("free", path, "|| rule.free || trees[i]", "|| trees[i]"),
    ("prior_gate", path, "r.gate < rule.gate", "r.gate <= rule.gate"),
    ("paid_gate", path, "&& !r.free &&", "&&"),
    ("gate", path, "prior < rule.gate", "prior <= rule.gate"),
    ("all", path, "rule.parents.iter().any", "rule.parents.iter().all"),
    ("partial", path, "ranks[j] == RULES[j].cap(level)", "ranks[j] != 0"),
    ("clap", path, "rule.need != 0", "false"),
    ("purchased", "loadout.rs", "if free == paid", "if false"),
    ("explicit", "loadout.rs", "rank >= max || choice", "rank > max || choice"),
    ("full", "loadout.rs", "rank = max;", "rank = first.ranks;"),
]
m.SUITES["tree"] = (("fury::tree::tests::",), mutations)

if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        base = Path(temp)
        crate = base / "standalone" / m.ROOT.name
        shutil.copytree(
            m.ROOT,
            crate,
            ignore=shutil.ignore_patterns("target", "__pycache__", "tests", "examples"),
        )
        (base / "docs").symlink_to(m.ROOT.parents[1] / "docs")
        (crate.parent / "fury-poc").symlink_to(m.ROOT.parent / "fury-poc")
        with Path(sys.argv[1]).open("x", newline="") as out:
            writer = csv.writer(out, lineterminator="\n")
            writer.writerow(
                "mutation source before after exit status tests failed".split()
            )
            sys.exit(0 if m.run(crate, writer, "tree") else 1)
