"""Small integration check of external screening, not an accuracy benchmark."""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
from marks_armor import RINGS, w
from retail_search.roster import search_profile
from retail_search.audit import audit

SEED = 367000000
OUTPUT = Path("tests/roster_fire.json")


def run(sim, path):
    profile = path.read_text()
    rings = [
        s.removesuffix(",enchant_id=7967")
        for s in profile.splitlines()
        if s.startswith(("finger1=", "finger2="))
    ]
    if len(rings) != 2 or path.name != "MID2_Mage_Fire.simc":
        raise ValueError("Expected the pinned Fire profile")

    def sample(k, n, seed):
        overrides = [
            line + (f",enchant_id={v}" if v else "")
            for line, v in zip(rings, RINGS[k], strict=True)
        ]
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "mage.json"
            subprocess.run(
                [
                    sim,
                    path,
                    *overrides,
                    "threads=1",
                    "max_time=120",
                    "vary_combat_length=0",
                    "fixed_time=1",
                    f"iterations={n+1}",
                    f"seed={seed}",
                    f"json2={report}",
                ],
                check=True,
                capture_output=True,
            )
            data = json.loads(report.read_text())
        actor = data["sim"]["players"][0]
        dps = actor["collected_data"]["dps"]
        if (
            data["git_revision"] != w.REVISION
            or actor["specialization"] != "Fire Mage"
            or data["sim"]["options"]["seed"] != seed
            or dps["count"] != n
            or any(
                actor["gear"][slot]["encoded_item"] != item
                for slot, item in (s.split("=", 1) for s in overrides)
            )
        ):
            raise ValueError("Unexpected Fire control")
        return dict(n=n, seed=seed, dps=dps["mean"], se=dps["mean_std_dev"])

    def wrong_model(*args):
        raise AssertionError("Wrong specialization")

    result = search_profile(
        63,
        profile,
        range(len(RINGS)),
        dict(sentinel=wrong_model, slayer=wrong_model, slayer_mid2=wrong_model),
        sample,
        seed=SEED,
        budgets=(100,),
        reference_n=100,
        workers=4,
    )
    OUTPUT.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        run(sys.argv[1], Path(sys.argv[2]))
    data = json.loads(OUTPUT.read_text())
    scores = data["scores"]
    if (
        data["method"] != "reference"
        or list(scores) != list(map(str, range(len(RINGS))))
        or any(
            row["seed"] != SEED + i or row["n"] != 100
            for i, row in enumerate(scores.values())
        )
    ):
        raise ValueError("Incomplete external screen")
    expected = sorted(range(len(RINGS)), key=lambda i: -scores[str(i)]["dps"])[:5]
    if expected != data["final"]["shortlist"]:
        raise ValueError("Wrong shortlist")
    audit(data["final"], (100,), SEED + len(RINGS))
    print("Fire", len(scores), expected, data["final"]["resolved"])
