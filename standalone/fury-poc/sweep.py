"""Independent Patchwerk references, followed by offline Rust estimates."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json, sys, subprocess, tempfile
from trials import cases, item, replace, opts
from offline import BUILD


def grid():
    bases = dict(cases())
    for name, lvl, ench in [
        ("Elkardia", 139, 0),
        ("MID1", 289, 8041),
        ("MID2", 344, 8689),
    ]:
        base = bases[name + "-base"]
        rings = {"base": base}
        for ident in (248046, 248047, 249621, 249620, 249622, 251115):
            for delta in (0, 10):
                suffix = ",gem_id=240900,enchant_id=7967" if ench and delta else ""
                rings[f"{ident}_{lvl+delta}"] = replace(
                    base, "finger1", item(ident, lvl + delta) + suffix
                )
        for label, data in rings.items():
            yield f"{name}-{label}-base", data
            for axe in (249671, 251117):
                for delta, enhanced in (
                    [(0, False), (0, True), (10, False), (10, True)]
                    if ench
                    else [(-5, False), (0, False), (5, False), (10, False)]
                ):
                    suffix = f",enchant_id={ench}" if enhanced else ""
                    weapon = f"{axe}_{lvl+delta}" + ("_ench" if enhanced else "")
                    yield f"{name}-{label}-{weapon}", replace(
                        data, "main_hand", item(axe, lvl + delta) + suffix
                    )


def reference(pair):
    i, (name, data) = pair
    seed = 2745000 + i
    n = 3000 if name.endswith("-base-base") else 400
    result = simulate(sim, name, data, seed, n)
    print(name, flush=True)
    return result


def simulate(sim, name, data, seed, n):
    with tempfile.TemporaryDirectory() as folder:
        f = Path(folder) / "input.simc"
        out = f.with_suffix(".json")
        f.write_text(data)
        subprocess.run(
            [
                sim,
                str(f),
                *opts,
                f"iterations={n+1}",
                f"seed={seed}",
                f"json={out},version=2",
            ],
            capture_output=True,
            check=True,
        )
        report = json.loads(out.read_text())
    p = report["sim"]["players"][0]
    d = p["collected_data"]["dps"]
    if (
        report["git_revision"] != BUILD
        or report["sim"]["options"]["seed"] != seed
        or d["count"] != n
        or any(a["name"] == "slayers_strike" for a in p["stats"])
        != name.startswith("MID")
    ):
        raise ValueError(name)
    return name, dict(dps=d["mean"], se=d["mean_std_dev"], seed=seed, n=n)


if __name__ == "__main__":
    sim = sys.argv[1]
    if len(sys.argv) > 2:
        from prepare import prepare

        prepare(sim, grid(), Path("inputs/sweep-cache.json"))
        sys.exit(0)
    with ThreadPoolExecutor(6) as pool:
        results = dict(pool.map(reference, enumerate(grid())))
    Path("sweep_simc.json").write_text(json.dumps(results, indent=2) + "\n")
