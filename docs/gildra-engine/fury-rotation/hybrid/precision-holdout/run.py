"""Run from standalone/retail-market. Two complete plate runs always come first."""

import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
from select_cases import HERE, INPUT, PARAMS

sys.path.insert(0, str(Path("../retail-formulas").resolve()))
from measure_hybrid_scaling import measure


def records(exe, out, final_groups=None):
    cases = list(csv.DictReader((HERE / "cases.csv").read_text().splitlines()))
    out.mkdir()
    with (out / "time.csv").open("x") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow("mode region wall_s user_s sys_s rss_kib digest".split())
        for mode in (["plate"] if final_groups else ["plate", "control"]):
            for region in ("eu", "us"):
                a, b = [v for v in cases if v["region"] == region]
                if a["job"] != b["job"]:
                    raise ValueError(region)
                with tempfile.TemporaryDirectory() as work:
                    root = Path(work) / "out"
                    cmd = [
                        str(exe),
                        mode,
                        str(Path("data").resolve()),
                        str(
                            Path(
                                "../../apps/web/tests/auction/completion/fixtures"
                            ).resolve()
                        ),
                        str(INPUT / a["profile"]),
                        "8",
                        "2",
                        *(str(k) for k in PARAMS[mode]),
                        str(root),
                        "--memory-mib",
                        "192",
                        "--also",
                        str(INPUT / b["profile"]),
                    ]
                    if final_groups:
                        cmd += ["--final-groups", str(final_groups)]
                    _, cost = measure([*cmd, a["job"]])
                    rows = [
                        {
                            p.stem: json.loads(p.read_bytes())
                            for p in (root / str(i)).glob("*.json")
                        }
                        for i in [0, 1]
                    ]
                    result = {
                        p.stem: json.loads(p.read_bytes()) for p in root.glob("*.json")
                    }
                    result["actors"] = rows
                    content = (
                        json.dumps(
                            result,
                            sort_keys=True,
                            separators=(",", ":"),
                            allow_nan=False,
                        )
                        + "\n"
                    )
                    (out / f"{mode}-{region}.json").write_text(content)
                    writer.writerow(
                        [
                            mode,
                            region,
                            *cost.values(),
                            sha256(content.encode()).hexdigest(),
                        ]
                    )
                    stream.flush()
                    print(mode, region, cost, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("binary", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--final-groups", type=int, choices=[8192])
    args = parser.parse_args()
    records(args.binary.resolve(), args.folder, args.final_groups)
