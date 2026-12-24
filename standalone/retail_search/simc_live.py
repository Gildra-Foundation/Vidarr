"""Offline SimC adapter for trusted local profiles and exact gear overrides."""

from pathlib import Path
import json
import subprocess
import tempfile
from .encounters import PRESETS

MANIFEST = json.loads(
    (Path(__file__).parents[1] / "retail-formulas/data/manifest.json").read_text()
)


def check_report(
    data, spec, overrides, n, seed, duration, *, encounter=PRESETS["single"]
):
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
    ):
        raise ValueError("SimC build or encounter mismatch")
    players = sim["players"]
    if spec == 1473:
        # SimC automatically adds allied actors to Augmentation reports.
        # This metric is personal DPS, never the sum of the simulated party.
        players = [
            p
            for p in players
            if not (
                p["specialization"] == "Unknown"
                and p.get("race") == "none"
                and p.get("talents") == ""
            )
        ]
    if len(players) != 1:
        raise ValueError("Expected a single player after excluding synthetic allies")
    actor = players[0]
    # Augmentation may have an automatically generated tank ally.
    encounter.check(
        sim,
        duration=duration,
        tank=any(p.get("role") == "tank" for p in sim["players"]),
    )
    if actor.get("valid_fight_style") is not True:
        raise ValueError("SimC does not validate this fight style for the actor")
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


def simulate_report(
    binary, profile, overrides, n, seed, *, duration=120, encounter=PRESETS["single"]
):
    with tempfile.TemporaryDirectory() as work:
        report = Path(work) / "result.json"
        process = subprocess.run(
            [
                binary,
                profile,
                *(f"{slot}={value}" for slot, value in overrides.items()),
                "threads=1",
                *encounter.timing(duration),
                "vary_combat_length=0",
                *encounter.arguments(),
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
        return json.loads(report.read_bytes())


def measure(
    binary,
    profile,
    spec,
    overrides,
    n,
    seed,
    *,
    duration=120,
    encounter=PRESETS["single"],
):
    data = simulate_report(
        binary, profile, overrides, n, seed, duration=duration, encounter=encounter
    )
    return check_report(data, spec, overrides, n, seed, duration, encounter=encounter)
