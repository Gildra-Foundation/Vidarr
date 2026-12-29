"""CLI process times and deterministic per-build output, with and without sharing."""

import csv
import json
from hashlib import sha256
from pathlib import Path
from statistics import median
import sys
import tempfile

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE.parent / "cold"))
from measure import PROFILE, FIX, DATA, JOBS, measure

PROFILES = [
    PROFILE,
    BASE.parent / "profile/choices/build1.simc",
    *[BASE.parent / f"profile-paths/thane-{x}.simc" for x in ("spec", "class-hero")],
]
CONFIGS = {
    "serial": (128, [(0, 1, 2, 3)]),
    "parallel": (256, [(0, 1, 2, 3)]),
    "separate": (128, [(i,) for i in range(4)]),
}


def schedule():
    for iteration in range(3):
        names = list(CONFIGS)
        for name in names[iteration:] + names[:iteration]:
            mib, runs = CONFIGS[name]
            for i, batch in enumerate(runs):
                yield iteration, name, i, mib, batch


def canonical(x):
    return json.dumps(x, sort_keys=True, allow_nan=False, separators=(",", ":")) + "\n"


def record(exe, dest):
    dest.mkdir()
    with (dest / "runs.csv").open("x") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(
            "iteration config process wall_s cpu_user_s cpu_sys_s rss_kib fingerprints".split()
        )
        for iteration, name, i, mib, batch in schedule():
            profiles = [PROFILES[j] for j in batch]
            with tempfile.TemporaryDirectory() as root:
                out = Path(root) / "output"
                args = [
                    str(exe),
                    "plate",
                    str(DATA),
                    str(FIX),
                    str(profiles[0]),
                    "8",
                    "4",
                    "56113",
                    "4096",
                    str(out),
                    "--memory-mib",
                    str(mib),
                ]
                for profile in profiles[1:]:
                    args.extend(["--also", str(profile)])
                args.append(JOBS[5])
                _, timing = measure(args)
                headers = json.loads((out / "complete.json").read_bytes())
                if headers["complete_market"] or len(headers["jobs"]) != len(batch):
                    raise ValueError("coverage")

                def retain(key, raw):
                    path = dest / key
                    if path.exists() and path.read_text() != raw:
                        raise ValueError("non-determinism " + key)
                    path.write_text(raw)
                    return sha256(raw.encode()).hexdigest()

                key = f"{name}-{i}.json" if name == "separate" else f"{name}.json"
                hashes = [retain(key, (out / "resources.json").read_text())]
                for ix, j in enumerate(batch):
                    data = {
                        p.stem: json.loads(p.read_bytes())
                        for p in (out / str(ix)).glob("*.json")
                    }
                    data["summary"] = headers["jobs"][ix]
                    hashes.append(retain(f"build-{j}.json", canonical(data)))
                writer.writerow(
                    [iteration, name, i, *timing.values(), " ".join(hashes)]
                )
                stream.flush()


def check(dest, redistributed=False):
    records = list(csv.DictReader((dest / "runs.csv").read_text().splitlines()))
    timings = {}
    for row, (iteration, name, i, mib, batch) in zip(records, schedule(), strict=True):
        if (row["iteration"], row["config"], row["process"]) != (
            str(iteration),
            name,
            str(i),
        ):
            raise ValueError("schedule")
        key = (
            f"{name}-{i}.json"
            if redistributed and name == "separate"
            else f"{name}.json"
        )
        files = [dest / key, *[dest / f"build-{j}.json" for j in batch]]
        if row["fingerprints"].split() != [
            sha256(p.read_bytes()).hexdigest() for p in files
        ]:
            raise ValueError("changed content")
        res = json.loads(files[0].read_bytes())
        if (
            res["profiles"],
            res["preparations"],
            res["markets"],
            res["captures"],
            res["limit_bytes"],
        ) != (len(batch), 1, 1, 1, mib << 20):
            raise ValueError("bad plan")
        if (
            res["workers"] != [2 if name == "parallel" else 8] * len(batch)
            or not 0 < res["prepared_bytes"] <= res["reserved_prepared_bytes"]
        ):
            raise ValueError("bad workers")
        if redistributed:
            if res["refinement_workers"] != [8 if j == 1 else 0 for j in batch]:
                raise ValueError("confirmation grant")
            for path in files[1:]:
                if path.read_bytes() != (BASE / "results" / path.name).read_bytes():
                    raise ValueError("ranking changed after redistribution")
        n = 4 if name == "parallel" else 1
        if res["shared_bytes"] + sum(res["request_bytes"][:n]) > res["limit_bytes"]:
            raise ValueError("overcommitted")
        wall, user, system, peak = (
            float(row[k]) for k in ("wall_s", "cpu_user_s", "cpu_sys_s", "rss_kib")
        )
        if not all(0 < x < 1e8 for x in (wall, user, system, peak)):
            raise ValueError("timing")
        costs = timings.setdefault((name, iteration), [0, 0, 0])
        costs[0] += wall
        costs[1] += user + system
        costs[2] = max(costs[2], peak / 1024)
    for name in CONFIGS:
        wall, cpu, rss = zip(*(timings[name, i] for i in range(3)))
        print(
            f"{name} wall={median(wall):.6f} [{min(wall):.6f},{max(wall):.6f}] cpu={median(cpu):.6f} peak_MiB={max(rss):.3f}"
        )
    for i, profile in enumerate(PROFILES):
        r = json.loads((dest / f"build-{i}.json").read_bytes())
        reference = json.loads(
            (BASE.parent / "level-market/runs/plate-5.json").read_bytes()
        )
        if i == 0 and r != reference:
            raise ValueError("different Elkardia ranking")
        if r["audit"] != {
            **reference["audit"],
            "profile_sha256": sha256(profile.read_bytes()).hexdigest(),
        }:
            raise ValueError("actor or market mismatch")
        if r["frozen"]["unique"] != 4301 or len(r["frozen"]["predictions"]) != 5:
            raise ValueError("candidates")
        s = r["summary"]
        result = r[s["stage"]]
        rows = result["ranking"]
        if {0, *[p["index"] for p in r["frozen"]["predictions"]]} != {
            p["index"] for p in rows
        } or rows[0]["index"] != s["leader"]:
            raise ValueError("verification")
        equipped = next(p["dps"] for p in rows if p["index"] == 0)
        print(
            f"{profile.name} groups={result['groups']} equipped={equipped:.3f} pick={s['leader']} gain={rows[0]['gain_pct']:.6f} se_pp={rows[0]['se_pp']:.6f} unresolved={s['unresolved']}"
        )


if __name__ == "__main__":
    if len(sys.argv) == 3:
        record(Path(sys.argv[1]).resolve(), Path(sys.argv[2]))
        check(Path(sys.argv[2]), True)
    elif len(sys.argv) == 2:
        check(Path(sys.argv[1]), True)
    else:
        check(BASE / "results")
