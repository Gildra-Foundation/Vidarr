"""Cross-check each summed candidate by equipping its auction items as owned."""

from pathlib import Path
import tempfile
import json
import sys
import subprocess as sp
from pair import HERE, PROFILE


def equip(pair):
    replace = dict(zip(("head", "chest"), pair["lots"], strict=True))
    lines = []
    for line in PROFILE.read_text().splitlines():
        slot = line.partition("=")[0]
        if slot in replace:
            line = f"{slot}=variant/eu-20261224/1925/{replace[slot]}"
        lines.append(line)
    return "\n".join(lines) + "\n"


def audit(exe):
    forecast = json.loads((HERE / "results/rows.jsonl").read_text().splitlines()[0])
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        files = []
        for pair in forecast["gear"]:
            profile = root / f'{pair["id"]}.simc'
            profile.write_text(equip(pair))
            files.append(str(profile))
        out = root / "output"
        sp.run(
            [
                str(exe),
                "audit",
                "data",
                "../../apps/web/tests/auction/completion/fixtures",
                files[0],
                "8",
                "2",
                "15977",
                "2",
                str(out),
                "--memory-mib",
                "192",
                *(v for fn in files[1:] for v in ("--also", fn)),
                "eu-20261224/1925/0",
            ],
            check=True,
        )
        summary = json.loads((out / "complete.json").read_bytes())
        if summary["jobs"] != [{"stage": "frozen"}] * 6:
            raise ValueError("unexpected sampling")
        for i, pair in enumerate(forecast["gear"]):
            actor = json.loads((out / str(i) / "actor.json").read_bytes())
            print(
                json.dumps(
                    {"id": pair["id"], "actor": actor},
                    sort_keys=True,
                    separators=(",", ":"),
                )
            )


if __name__ == "__main__":
    audit(Path(sys.argv[1]).resolve())
