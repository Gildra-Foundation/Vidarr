"""Reproduce the fixed static audit, then inject one fault at a time in disposable copies."""

import subprocess
import sys
import tempfile
from pathlib import Path

import audit


def main(mirror):
    here = Path(__file__).resolve().parent
    expected = (here / "report.json").read_bytes()
    source = Path(audit.__file__).read_text()
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "audit.py"
        for name, old, new in (
            ("baseline", None, None),
            (
                "unguarded Berserking",
                'options = row["options"]',
                'options = "-" if line == 37 else row["options"]',
            ),
            ("double AP", "buff_ap=ap,", "buff_ap=ap * 2,"),
            ("nearest AP", 'Decimal("0.001")', 'Decimal("0.5")'),
            ("copy troll offset to orc", '("orc", 1757)', '("orc", 1763)'),
            ("read cooldown as GCD", "gcd_ms=int(row[17])", "gcd_ms=int(row[16])"),
            (
                "snapshot all ticks",
                "flags=int(row[6], 16)",
                "flags=int(row[6], 16) | 0x8000",
            ),
        ):
            if old:
                audit.check(source.count(old), 1, name)
            target.write_text(source if not old else source.replace(old, new))
            run = subprocess.run(
                [sys.executable, "-B", target, mirror], capture_output=True
            )
            if not old:
                run.check_returncode()
                audit.check(run.stdout == expected, True, "baseline report")
                print("baseline MATCH")
            elif run.returncode:
                error = run.stderr.decode().splitlines()[-1]
                if not error.startswith("ValueError:"):
                    raise RuntimeError(error)
                print(name, "KILLED", error)
            else:
                audit.check(run.stdout == expected, False, f"{name} survived")
                print(name, "KILLED report diff")


if __name__ == "__main__":
    main(sys.argv[1])
