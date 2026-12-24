"""Offline SimC adapter for trusted local profiles and exact gear overrides."""

from pathlib import Path
import json
import subprocess
import tempfile

MANIFEST = json.loads(
    (Path(__file__).parents[1] / "retail-formulas/data/manifest.json").read_text()
)


def check_report(data, spec, overrides, n, seed, duration):
    sim = data["sim"]
    options = sim["options"]
    dbc = options["dbc"]
    if (
        data["git_revision"] != MANIFEST["revision"]
        or dbc["version_used"] != "Live"
        or dbc["Live"]["wow_version"] != MANIFEST["build"]
        or options["seed"] != seed
        or options["iterations"] != n + 1
        or options["threads"] != 1
        or options["vary_combat_length"] != 0
        or options["fight_style"] != "Patchwerk"
        or options["max_time"] != duration
        or not options["fixed_time"]
    ):
        raise ValueError("SimC build or encounter mismatch")
    (actor,) = sim["players"]
    if actor["level"] != MANIFEST["level"]:
        raise ValueError("Unexpected player level")
    name = MANIFEST["specs"][str(spec)][1].replace("_", "")
    words = actor["specialization"].upper().split()
    if not any("".join(words[i:] + words[:i]) == name for i in range(1, len(words))):
        raise ValueError("Unexpected specialization: " + actor["specialization"])
    for slot, encoded in overrides.items():
        if actor["gear"][slot]["encoded_item"] != encoded:
            raise ValueError(f"SimC gear mismatch in {slot}")
    dps = actor["collected_data"]["dps"]
    if dps["count"] != n:
        raise ValueError("Unexpected SimC sample size")
    return dict(n=n, seed=seed, dps=dps["mean"], se=dps["mean_std_dev"])


def measure(binary, profile, spec, overrides, n, seed, *, duration=120):
    with tempfile.TemporaryDirectory() as work:
        report = Path(work) / "result.json"
        process = subprocess.run(
            [
                binary,
                profile,
                *(f"{slot}={value}" for slot, value in overrides.items()),
                "threads=1",
                "fixed_time=1",
                "vary_combat_length=0",
                "fight_style=Patchwerk",
                f"max_time={duration}",
                f"iterations={n + 1}",
                f"seed={seed}",
                f"json2={report}",
            ],
            capture_output=True,
            text=True,
            timeout=300,
        )
        if process.returncode:
            raise RuntimeError((process.stderr or process.stdout)[-500:])
        return check_report(
            json.loads(report.read_bytes()), spec, overrides, n, seed, duration
        )
