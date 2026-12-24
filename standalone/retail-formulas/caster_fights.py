"""Reproducible, disjoint training logs and blind full-actor SimC measurements."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import gzip, hashlib, json, re, subprocess, sys, tempfile
from source import REVISION

PROFILES = {
    63: "Mage_Fire",
    64: "Mage_Frost",
    258: "Priest_Shadow",
    265: "Warlock_Affliction",
    266: "Warlock_Demonology",
}
TRACES = {spec: 2048 if spec == 63 else 384 for spec in PROFILES}
SEEDS = {
    "train": 410000000,
    "reference": 510000000,
    "confirm": 710000000,
    "holdout": 810000000,
}
RUNS = 4000
HIT = re.compile(
    r"^([\d.]+) Player '([^']+)' Action '([^']+)' \((\d+)\) (hits|ticks).*?Enemy 'Fluffy_Pillow' for ([\d.]+) \w+ damage \((\w+)\)",
    re.M,
)


def run(sim, root, spec, index, mode):
    train = mode == "train"
    profile = root / "profiles/MID2" / ("MID2_" + PROFILES[spec] + ".simc")
    seed = SEEDS[mode] + 10000 * spec + index
    n = 1 if train else RUNS
    args = [
        sim,
        str(profile),
        "threads=1",
        "max_time=180",
        "fixed_time=1",
        "vary_combat_length=0",
        f"iterations={1 if train else n+1}",
        f"seed={seed}",
    ]
    if train:
        args.append("log=1")
    elif index:
        (chest,) = [
            line
            for line in profile.read_text().splitlines()
            if line.startswith("chest=")
        ]
        if ",enchant_id=7987" not in chest:
            raise ValueError(chest)
        args.append(chest.replace(",enchant_id=7987", ""))
    with tempfile.TemporaryDirectory() as temp:
        dest = Path(temp) / "report.json"
        log = subprocess.run(
            [*args, "json2=" + str(dest)], capture_output=True, check=True, text=True
        ).stdout
        doc = json.loads(dest.read_text())
    (actor,) = doc["sim"]["players"]
    data = actor["collected_data"]
    if (
        doc["git_revision"] != REVISION
        or doc["sim"]["options"]["seed"] != seed
        or data["dps"]["count"] != n
        or data["fight_length"]["mean"] != 180
        or ("enchant_id=7987" in actor["gear"]["chest"]["encoded_item"])
        != bool(train or not index)
    ):
        raise ValueError((spec, index, seed))
    result = dict(
        spec=spec,
        seed=seed,
        revision=REVISION,
        profile=hashlib.sha256(profile.read_bytes()).hexdigest(),
        power=data["buffed_stats"]["stats"]["spell_power"],
    )
    if train:
        events = []
        for t, owner, spell, key, kind, value, outcome in HIT.findall(log):
            pet = owner.removeprefix(actor["name"]).lstrip("_")
            events.append(
                (
                    round(float(t) * 1000),
                    pet,
                    spell,
                    int(key),
                    kind == "ticks",
                    outcome,
                    float(value),
                )
            )
        if abs(sum(x[-1] for x in events) / 180 - data["dps"]["mean"]) > 0.001:
            raise ValueError(("missing damage", spec, seed))
        actions = [
            (
                round(a["time"] * 1000),
                a["name"],
                a.get("resources", {}),
                {b["name"]: b["stacks"] for b in a.get("buffs", [])},
            )
            for a in data["action_sequence"]
        ]
        result.update(actions=actions, events=events)
    else:
        result.update(
            removed=index, n=n, dps=data["dps"]["mean"], se=data["dps"]["mean_std_dev"]
        )
    return result


def capture(sim, root, folder, mode):
    train = mode == "train"
    folder.mkdir(exist_ok=True, parents=True)

    def job(pair):
        spec, i = pair
        path = folder / f"{spec}-{i}.json.gz"
        if train and path.exists():
            return
        data = run(sim, root, spec, i, mode)
        if not train:
            return data
        temp = path.with_suffix(".tmp")
        temp.write_bytes(gzip.compress(json.dumps(data).encode(), compresslevel=1))
        temp.replace(path)

    with ThreadPoolExecutor(5) as pool:
        rows = list(
            pool.map(
                job,
                [(s, i) for s in PROFILES for i in range(TRACES[s] if train else 2)],
            )
        )
    if not train:
        (folder / f"{mode}.json").write_text(json.dumps(rows, indent=2) + "\n")


if __name__ == "__main__":
    _, mode, sim, root, folder = sys.argv
    if mode not in SEEDS:
        raise ValueError(mode)
    capture(sim, Path(root), Path(folder), mode)
