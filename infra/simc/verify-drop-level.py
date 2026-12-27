"""Audit the era-one curve against pinned DBC inputs and independent auction levels."""

import argparse
import csv
import json
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]


def verify(binary, command, expected):
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(
            [
                binary,
                "warrior=Fury",
                "spec=fury",
                "level=90",
                "race=human",
                "main_hand=,id=224631,source=local,drop_level=77,content_tuning=5402,bonus_id=1682/6652/10382/10844",
                "off_hand=,id=224636,source=local,drop_level=70,content_tuning=2832,bonus_id=1705/6652/10382/10844",
                "temporary_enchant=disabled",
                command,
                "iterations=2",
                "threads=1",
                "max_time=5",
                "json=report.json,version=2,full_states=0",
            ],
            cwd=tmp,
            check=True,
            stdout=subprocess.DEVNULL,
            timeout=60,
        )
        report = json.loads((Path(tmp) / "report.json").read_bytes())
    slot = command.split("=")[0]
    item = report["sim"]["players"][0]["gear"][slot]
    if (
        report["git_revision"] != "18428cd"
        or item["unknown_bonus_count"]
        or item["ilevel"] != expected
        or item["required_level"] != 70
    ):
        raise ValueError(f"{command}: expected {expected}/70, got {item}")
    print(command, expected)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("binary", type=lambda s: Path(s).resolve())
    binary = p.parse_args().binary
    with (ROOT / "docs/gildra-engine/market-drop-10382.csv").open() as f:
        rows = list(csv.DictReader(f))
    seen = set()
    for r in rows:
        if int(r["auction"]) not in {1858476012, 1860011111, 1860011066, 1859556737}:
            continue
        slot = "head" if r["item"] == "224616" else "main_hand"
        command = (
            f'{slot}=,id={r["item"]},source=local,context={r["context"]},'
            f'content_tuning={r["tuning"]},bonus_id={r["bonuses"]}'
        )
        verify(binary, command + ",drop_level=" + r["drop"], int(r["tsm69587"]))
        if r["drop"] == "79":
            # Historical SimC value, deliberately not certified as an in-game level.
            verify(binary, command, 356)
        seen.add(r["drop"])
    if seen != {"70", "77", "78", "79"}:
        raise ValueError("incomplete controls")
