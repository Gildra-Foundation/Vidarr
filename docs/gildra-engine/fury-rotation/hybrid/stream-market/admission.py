"""Launch from standalone/retail-formulas with PYTHONPATH=. and the built example."""

from pathlib import Path
import subprocess
import sys
import tempfile

from measure_fury_stream import CASES, MARKETS, NAMES, filename, require

binary = Path(sys.argv[1]).resolve(strict=True)
saved = Path(__file__).resolve().parent / "runs"
with tempfile.TemporaryDirectory() as work:
    missing = Path(work) / "missing.tsv"
    for extra, errors in [
        ("omnium_talents=136822/136823:1", ["136822", "136823"]),
        ("actions=/attack\ndps=1\nposition=front", ["actions", "dps", "position"]),
    ]:
        src = Path(work) / "actor.simc"
        src.write_text(CASES["Elkardia"].read_text() + "\n" + extra)
        failure = subprocess.run(
            [binary, "--profile", src, "static", missing, "1", "1"],
            text=True,
            capture_output=True,
            timeout=10,
        )
        require(failure.returncode == 1 and not failure.stdout, "partial ranking")
        require(
            "before scoring" in failure.stderr
            and all(s in failure.stderr for s in errors),
            failure.stderr,
        )
        print(failure.stderr.strip())
    for name in NAMES:
        for realm, (fixture, *_) in MARKETS.items():
            output = subprocess.check_output(
                [binary, "--profile", CASES[name], "static", fixture, "10000000", "8"],
                timeout=30,
            )
            require(
                output == (saved / filename(name, realm, "static", 8)).read_bytes(),
                (name, realm),
            )
            print(name, realm, "matched")
