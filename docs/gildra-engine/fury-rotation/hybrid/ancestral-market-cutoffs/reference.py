"""Compile the direct-product control and feed it the six archived slot receipts."""

import csv
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def main(lib, mutate):
    here = Path(__file__).resolve().parent
    with (here.parent / "ancestral-market/views.csv").open() as source:
        markets = list(
            dict.fromkeys(
                f'{r["snapshot"]}/{r["realm"]}' for r in csv.DictReader(source)
            )
        )
    archive = json.loads((here.parent / "independent-gear/scan.json").read_text())
    inputs = []
    for group in archive:
        for record in group:
            if "key" not in record:
                continue
            proof = record["proof"]
            stats = record["kit"]["stats"]
            head, chest = [
                proof[s]["source"]["plain"]["stats"] for s in ("head", "chest")
            ]
            inputs.append(
                ",".join(
                    map(str, [record["key"], record["level"], *stats, *head, *chest])
                )
            )
    with tempfile.TemporaryDirectory() as work:
        exe = Path(work) / "reference"
        deps = [f"-Ldependency={d}" for d in sorted(lib.glob("build/*/*/out"))]

        def build(source):
            subprocess.run(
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

        source = here / "reference.rs"
        if mutate:
            code = source.read_text()
            baseline = (here / "cutoffs.csv").read_text().splitlines()[1:7]
            out = csv.writer(sys.stdout, lineterminator="\n")
            out.writerow(["case", "old", "new", "rows_changed", "sha256"])
            path = Path(work) / "changed.rs"
            for name, old, new in [
                ("control", "", ""),
                ("wrong_rank", "ratings[1] == ratings[2]", "ratings[2] == ratings[3]"),
                ("unlimited_budget", "if p + q > MAX_COPPER", "if false"),
                ("double_helmet", "stats[i] - own_h[i]", "stats[i]"),
                ("no_equipped_chest", ".chain([(0, 0, *own_c)])", ""),
                ("restored", "", ""),
            ]:
                if old and code.count(old) != 1:
                    raise ValueError(name)
                path.write_text(code.replace(old, new) if old else code)
                build(path)
                actual = subprocess.run(
                    [exe, markets[0]],
                    input="\n".join(inputs),
                    capture_output=True,
                    text=True,
                    check=True,
                ).stdout
                changed = sum(
                    a != b for a, b in zip(actual.splitlines(), baseline, strict=True)
                )
                if bool(old) != bool(changed):
                    raise ValueError(name)
                out.writerow(
                    [name, old, new, changed, sha256(actual.encode()).hexdigest()]
                )
            return
        build(source)
        print(
            "snapshot,realm,kit,level,feasible,unique,ties,head,chest,crit,haste,mastery,vers",
            flush=True,
        )
        subprocess.run([exe, *markets], input="\n".join(inputs), text=True, check=True)


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(), sys.argv[2:] == ["--mutate"])
