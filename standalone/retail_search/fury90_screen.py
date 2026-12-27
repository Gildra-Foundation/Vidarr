"""Independent SimC confirmation of Slayer finalists and the equipped set."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
import math
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from .fury_build import Native
from .fury90_import import archive, verify_actor
from .fury90_jade_native import armory_commands
from .fury81_combat import args
from .fury90_native import RATINGS

ALIASES = {"wrist": "wrists", "shoulder": "shoulders"}
NUMERIC = {"id", "context", "drop_level", "content_tuning", "enchant_id"}
LISTS = {"crafted_stats", "gem_id"}


def fields(encoded):
    """SimC omits context from encoded_item and sorts bonus IDs."""
    parts = encoded.split(",")[1:]
    result = dict(x.split("=") for x in parts)
    if len(result) != len(parts):
        raise ValueError("duplicate gear option")
    if "bonus_id" in result:
        result["bonus_id"] = sorted(map(int, result["bonus_id"].split("/")))
    return result


def changes(commands, equipped):
    result = {}
    for command in commands:
        name, raw = command.split("=", 1)
        slot = ALIASES.get(name, name)
        if (
            slot not in equipped
            or slot in result
            or raw.split(",")[0] not in ("", "gildra_candidate")
        ):
            raise ValueError("invalid or duplicate slot")
        options = fields(raw)
        for key, value in options.items():
            if key == "source" and value == "local":
                continue
            if key == "stats":
                host = fields(equipped[slot])
                bare = {
                    k: v
                    for k, v in options.items()
                    if k not in ("enchant_id", "gem_id")
                }
                if bare == host:
                    continue
            if key == "bonus_id" and value and min(value) > 0:
                continue
            if key in NUMERIC and re.fullmatch(r"[0-9]+", value):
                continue
            if key in LISTS and re.fullmatch(r"[0-9]+(?:/[0-9]+)*", value):
                continue
            raise ValueError(f"unverified {slot} option {key}")
        if int(options.get("id", 0)) <= 0 or any(c.isspace() for c in raw):
            raise ValueError("invalid gear override")
        result[slot] = slot + "=" + raw
    return result


def profile():
    raw, items, consumes = archive()
    armory = armory_commands(items)
    lines = [armory.get(line.split("=", 1)[0], line) for line in raw.splitlines()]
    equipped = {
        line.split("=", 1)[0]: line for line in lines if line.split("=", 1)[0] in items
    }
    if set(equipped) != set(items):
        raise ValueError("incomplete Armory profile")
    return lines, equipped, consumes


def check_gear(gear, requested, retained):
    if set(gear) != set(retained or requested):
        raise ValueError("incomplete equipped slots")
    for slot, item in gear.items():
        if slot not in requested:
            if item != retained[slot]:
                raise ValueError(f"unexpected change to retained {slot}")
            continue
        expected = fields(requested[slot])
        expected.pop("context", None)
        if (
            item["id"] != int(expected["id"])
            or not 0 < item["ilevel"] <= 1000
            or item["unknown_bonus_count"]
            or not item["content_tuning_known"]
            or not item["redirected_stats_known"]
            or item["required_level"] > 90
            or fields(item["encoded_item"]) != expected
        ):
            raise ValueError(f"unresolved replacement {slot} id={expected['id']}")
    return [gear[slot]["ilevel"] for slot in requested]


def result(report, settings, talents, consumes, requested, reference, seed):
    sim = report["sim"]
    opts = sim["options"]
    (actor,) = sim["players"]
    verify_actor(actor, talents)
    data = actor["collected_data"]
    dps = data["dps"]
    n = settings["iterations"] - 1
    if (
        report["git_revision"] != "18428cd"
        or not report["no_networking"]
        or opts["dbc"]["version_used"] != "Live"
        or opts["dbc"]["Live"]["build_level"] != 69587
        or any(opts[k] != v for k, v in settings.items())
        or opts["seed"] != seed
        or actor["role"] != "attack"
        or any(actor[k] != v for k, v in consumes.items())
        or data["fight_length"]["min"] != 120
        or data["fight_length"]["max"] != 120
        or dps["count"] != n
        or not 0 < dps["mean"] < math.inf
        or not 0 <= dps["mean_std_dev"] < math.inf
    ):
        raise ValueError("unexpected native fight")
    if reference is None:
        stats = data["buffed_stats"]["stats"]
        if [stats[k] for k in RATINGS] != [599, 976, 1174, 181]:
            raise ValueError("unexpected Armory baseline")
    levels = check_gear(actor["gear"], requested, reference)
    return dict(
        dps=dps["mean"],
        se=dps["mean_std_dev"],
        levels=levels if reference is not None else [],
        n=n,
        seed=seed,
    )


@contextmanager
def execute(binary, out, lines):
    with TemporaryDirectory(dir=out) as folder:
        path = Path(folder)
        (path / "fight.simc").write_text("\n".join(lines) + "\n")
        proc = subprocess.run(
            [binary, "fight.simc"],
            cwd=path,
            capture_output=True,
            timeout=600,
        )
        if proc.returncode:
            raise ValueError(f"SimC failed ({proc.returncode}): {proc.stderr[-500:]!r}")
        yield path


def confirm(root, out, commands, n, seed, workers, *, overlap=False):
    if n < 2 or seed <= 0 or workers < 1:
        raise ValueError("invalid combat sample")
    binary = Native.ENCHANTS.executable(root.resolve())
    Native.ENCHANTS.verify(binary)
    lines, equipped, consumes = profile()
    talents = next(
        line.split("=", 1)[1] for line in lines if line.startswith("talents=")
    )
    jobs = list(dict.fromkeys(map(tuple, commands)))
    jobs = [j for j in jobs if j]
    requested = {job: changes(job, equipped) for job in jobs}
    out.mkdir(parents=True, exist_ok=False)
    options = args(n, seed)
    settings = dict(
        iterations=n + 1,
        threads=1,
        max_time=120,
        vary_combat_length=0,
        fixed_time=True,
        desired_targets=1,
        optimal_raid=1,
        fight_style="Patchwerk",
        deterministic=0,
        target_error=0,
    )

    def evaluate(report, gear, reference):
        return result(report, settings, talents, consumes, gear, reference, seed)

    def standalone(change):
        text = [change.get(x.split("=", 1)[0], x) for x in lines]
        with execute(binary, out, text + options) as path:
            return json.loads((path / "report.json").read_bytes())

    def control():
        report = standalone({})
        baseline = evaluate(report, equipped, None)
        sim = report["sim"]
        return baseline, sim["players"][0]["gear"]

    if not overlap:
        baseline, original = control()
    scores = {}

    def single(job):
        return {job: evaluate(standalone(requested[job]), requested[job], original)}

    tmp = out / "scores.tmp"
    with tmp.open("x") as f, ThreadPoolExecutor(max_workers=workers) as pool:
        early = {}
        if overlap:
            # The caller runs equipped. Start at most workers - 1 independent
            # fights alongside it. Validate the control before scoring any job.
            early = {
                job: pool.submit(standalone, requested[job])
                for job in jobs[: workers - 1]
            }
            baseline, original = control()

        def save(part):
            for job, value in part.items():
                scores[job] = dict(value, base=baseline["dps"])
                print(json.dumps(dict(commands=job, **scores[job])), file=f)
            f.flush()

        save({(): baseline})
        rest = pool.map(single, jobs[len(early) :])
        for job, future in early.items():
            save({job: evaluate(future.result(), requested[job], original)})
        for part in rest:
            save(part)
    tmp.rename(out / "scores.jsonl")
    return scores
