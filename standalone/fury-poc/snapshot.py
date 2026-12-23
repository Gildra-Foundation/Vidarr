"""Isolate static gear inputs. Never open benchmark output in this step."""

from trials import cases, opts
from offline import BUILD
from pathlib import Path
import tempfile, subprocess, re, json, sys

binary, src = sys.argv[1:3]
rows = {
    int(v[0]): list(map(float, v))
    for line in (Path(src) / "engine/dbc/generated/expected_stat.inc")
    .read_text()
    .splitlines()
    if len(v := re.findall(r"\d+(?:\.\d+)?", line)) == 8
}


def snapshot(name, data, *, details=False):
    with tempfile.TemporaryDirectory() as d:
        t = Path(d)
        f = t / "input.simc"
        f.write_text(data)
        subprocess.run(
            [
                binary,
                str(f),
                *[o for o in opts if not o.startswith("max_time=")],
                "debug=1",
                "iterations=1",
                "max_time=2",
                "output=" + str(t / "debug"),
                "json=" + str(t / "snap") + ",version=2",
            ],
            capture_output=True,
            check=True,
        )
        report = json.loads((t / "snap").read_text())
        if report["git_revision"] != BUILD:
            raise ValueError("Unexpected SimC build")
        p = report["sim"]["players"][0]
        s = p["collected_data"]["buffed_stats"]["stats"]
        l = p["level"]
        k = rows[l][6]
        ap = s["attack_power"]
        if not name.startswith("MID"):
            log = (t / "debug").read_text().split("Precombat begins")[0]
            strength = float(
                re.search(r"Player '.*?' generic initial stats: +Str=(\d+)", log)[1]
            )
            computed = (strength + s["armor"] * 0.10) * 1.05
            if int(computed) == ap:
                ap = computed
        v = [
            ap,
            s["haste_pct"],
            s["crit_pct"],
            s["versatility_pct"],
            s["mastery_pct"],
            k / (k + rows[l + 3][3]),
        ]
        for slot in ("main_hand", "off_hand"):
            w = p["gear"][slot]["gildra_weapon"]
            v.extend(
                [w["dps"], w["speedSeconds"], (w["minDamage"] + w["maxDamage"]) / 2]
            )
        if details:
            return (
                v,
                p["gear"],
                (t / "debug").read_text().split("Precombat begins", 1)[0],
            )
        return v


if __name__ == "__main__":
    Path("inputs/stats.json").write_text(
        json.dumps({name: snapshot(name, data) for name, data in cases()}, indent=2)
        + "\n"
    )
