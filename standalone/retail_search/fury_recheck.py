"""Re-evaluate historical purchases affected by the era-one scale change."""

import argparse
import json
from pathlib import Path
from .fury_build import Native
from .fury_confirm import run
from .fury_screen import offers


def affected(root):
    commands = {
        cmd
        for cmd, _ in offers(root / "m49/catalog", root / "m62/staged/rust.jsonl")
        if any(
            "10382" in field.removeprefix("bonus_id=").split("/")
            for field in cmd.split(",")
            if field.startswith("bonus_id=")
        )
    }
    if len(commands) != 6 or not all(",drop_level=" in cmd for cmd in commands):
        raise ValueError("unexpected drop-level controls")
    pairs = [
        r["commands"]
        for r in json.loads((root / "m66/extra.json").read_bytes())
        if r["kind"] == "pair" and commands.intersection(r["commands"])
    ]
    if len(pairs) != 84:
        raise ValueError("missing historical pair")
    return [[c] for c in sorted(commands)] + pairs


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("root", type=lambda s: Path(s).resolve())
    p.add_argument("--workers", type=int, default=6)
    a = p.parse_args()
    run(
        a.root,
        a.root / "m69",
        2000,
        a.workers,
        191009,
        commands=affected(a.root),
        filename="recheck.jsonl",
        version=Native.DROPS,
    )
