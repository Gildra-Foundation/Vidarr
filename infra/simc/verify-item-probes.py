"""Check the wait-only report and the unsupported combat boundary on a market build."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile


def verify(binary, cls, spec, directory):
    def run(
        slots="head",
        name="gildra_variant_0",
        iterations=1,
        duration=1,
        action="wait,sec=1",
    ):
        env = os.environ.copy()
        env.pop("GILDRA_VARIANT_REPORT_SLOTS", None)
        if slots is not None:
            env["GILDRA_VARIANT_REPORT_SLOTS"] = slots
        return subprocess.run(
            [
                binary,
                f"{cls}={name}",
                f"spec={spec}",
                "role=attack",
                "level=90",
                "race=human",
                "temporary_enchant=disabled",
                "load_default_gear=1",
                f"actions={action}",
                "head=gildra_candidate,id=7050,source=local",
                f"iterations={iterations}",
                f"max_time={duration}",
                "fixed_time=1",
                "threads=1",
                "json2=probe.json",
            ],
            cwd=directory,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=30,
        )

    result = run()
    if result.returncode:
        raise ValueError(result.stdout)
    path = directory / "probe.json"
    (player,) = json.loads(path.read_bytes())["sim"]["players"]
    path.unlink()
    item = player["gear"]["head"]
    if (
        set(player) != {"name", "gear"}
        or player["name"] != "gildra_variant_0"
        or (
            item["id"],
            item["ilevel"],
            item["required_level"],
            item["gildra_metadata_version"],
        )
        != (7050, 12, 12, 2)
    ):
        raise ValueError(player)
    for change in (
        dict(slots=None),
        dict(slots="head,head"),
        dict(slots="invalid"),
        dict(name="combat"),
        dict(iterations=2),
        dict(duration=2),
        dict(action="auto_attack"),
    ):
        result = run(**change)
        if result.returncode == 0 or "is not currently supported" not in result.stdout:
            raise ValueError((spec, change, result.stdout))
    print(spec, "item report verified and 7 unsupported requests rejected")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    binary = parser.parse_args().binary.resolve(strict=True)
    with tempfile.TemporaryDirectory() as folder:
        for cls, spec in [("monk", "mistweaver"), ("paladin", "holy")]:
            verify(binary, cls, spec, Path(folder))
