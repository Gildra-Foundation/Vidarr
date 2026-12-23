"""Extract action lines, priority order and condition operands for review."""

import csv
import json
from pathlib import Path
import re
import sys
import subprocess
from source import BUILD, REVISION

EXPRESSIONS = set(
    "if target_if condition value value_else default interrupt_if cancel_if early_chain_if line_cd sec".split()
)


def export(src):
    revision = subprocess.check_output(
        ["git", "-C", str(src), "rev-parse", "HEAD"], text=True
    ).strip()
    if not revision.startswith(REVISION) or subprocess.check_output(
        [
            "git",
            "-C",
            str(src),
            "status",
            "--porcelain",
            "--",
            "ActionPriorityLists/default",
        ]
    ):
        raise ValueError("Dirty or mismatched APL source")
    manifest = json.loads(Path("data/manifest.json").read_text())
    if (
        manifest["revision"] != REVISION
        or BUILD
        not in (src / "engine/dbc/generated/trait_data.inc").read_text().splitlines()[0]
    ):
        raise ValueError("Wrong APL source build")
    files = {
        p.stem.replace("_", ""): p
        for p in (src / "ActionPriorityLists/default").glob("*.simc")
    }
    with open("apl.tsv", "w") as f, open("apl_coverage.tsv", "w") as c:
        summary = csv.writer(c, delimiter="\t", lineterminator="\n")
        summary.writerow(["id", "spec", "file", "rows", "expressions", "symbols"])
        f.write("spec\tline\tlist\tmode\taction\toptions\n")
        for spec, (_, name) in manifest["specs"].items():
            path = files.pop(name.lower().replace("_", ""), None)
            if path is None:
                summary.writerow([spec, name, "missing", 0, 0, 0])
                continue
            rows = expressions = 0
            symbols = set()
            for number, line in enumerate(path.read_text().splitlines(), 1):
                line = line.strip()
                if not line.startswith("actions"):
                    continue
                match = re.fullmatch(
                    r"actions(?:\.(\w+))?(\+?=)/?(\w+)(?:,(.*))?", line
                )
                if not match or "\t" in line:
                    raise ValueError((path, number))
                group, op, action, options = match.groups()
                for opt in (options or "").split(","):
                    key, _, value = opt.partition("=")
                    if key not in EXPRESSIONS:
                        continue
                    if key == "target_if":
                        value = re.sub("^(min|max|first):", "", value)
                    symbols.update(
                        set(re.findall(r"[A-Za-z][A-Za-z0-9._]*", value))
                        - {"floor", "ceil"}
                    )
                    expressions += 1
                f.write(
                    f"{spec}\t{number}\t{group or 'default'}\t{op}\t{action}\t{options or '-'}\n"
                )
                rows += 1
            summary.writerow([spec, name, path.name, rows, expressions, len(symbols)])
    if files:
        raise ValueError(list(files))


if __name__ == "__main__":
    export(Path(sys.argv[1]))
