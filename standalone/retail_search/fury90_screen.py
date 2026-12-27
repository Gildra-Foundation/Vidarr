"""Fresh M70 combat on the level-90 Armory Slayer, with one definition per slot.

Each call creates its own output directory. Commands are tuples of whole-slot
replacements. The empty tuple represents the equipped baseline. Results record
the input seed. M70 reseeds the deterministic screen after each iteration, so
both the parent and an unchanged child must reproduce the standalone control
including its final RNG seed. Standalone confirmation uses the native stream.
"""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
import math
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from .fury_build import Native
from .fury90_import import archive, verify_actor
from .fury90_jade_native import armory_commands
from .fury90_native import args, RATINGS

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
        or (not settings["deterministic"] and opts["seed"] != seed)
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
def execute(binary, out, lines, batch):
    with TemporaryDirectory(dir=out) as folder:
        path = Path(folder)
        (path / "fight.simc").write_text("\n".join(lines) + "\n")
        proc = subprocess.run(
            [binary, "fight.simc"],
            cwd=path,
            capture_output=True,
            timeout=600,
            env=dict(os.environ, GILDRA_SIMC_BATCH_SINGLE_INIT="1" if batch else "0"),
        )
        if proc.returncode:
            raise ValueError(f"SimC failed ({proc.returncode}): {proc.stderr[-500:]!r}")
        yield path


def batch_width(count, workers, balance=False):
    """Keep 64 as the hard cap. Avoid an almost empty last worker wave."""
    waves = max(1, math.ceil(count / (workers * 64))) if balance else 1
    return max(1, min(64, math.ceil(count / (workers * waves))))


def run(root, out, commands, n, seed, workers, batch, *, balance=False, overlap=False):
    if n < 2 or seed <= 0 or workers < 1:
        raise ValueError("invalid combat sample")
    if batch and overlap:
        raise ValueError("equipped overlap is for standalone confirmation only")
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
    if batch:
        # M70 clears profileset seeds unless both deterministic and single-init are enabled.
        # json2 makes SimC emit each child's gear, including statless and same-ID slots.
        options[options.index("deterministic=0")] = "deterministic=1"
        options[options.index("report_details=1")] = "report_details=0"
        options[-1] = "json2=report.json"
    settings = dict(
        iterations=n + 1,
        threads=1,
        max_time=120,
        vary_combat_length=0,
        fixed_time=True,
        desired_targets=1,
        optimal_raid=1,
        fight_style="Patchwerk",
        deterministic=int(batch),
        target_error=0,
    )

    def evaluate(report, gear, reference):
        return result(report, settings, talents, consumes, gear, reference, seed)

    def standalone(change):
        text = [change.get(x.split("=", 1)[0], x) for x in lines]
        with execute(binary, out, text + options, batch) as path:
            return json.loads((path / "report.json").read_bytes())

    def control():
        report = standalone({})
        baseline = evaluate(report, equipped, None)
        sim = report["sim"]
        return baseline, sim["players"][0]["gear"], sim["options"]["seed"]

    if not overlap:
        baseline, original, final_seed = control()
    scores = {}

    def single(job):
        return {job: evaluate(standalone(requested[job]), requested[job], original)}

    def group(page):
        extra = ["profileset_metric=dps"]
        # One identical child detects seed or option loss on the profileset path.
        for i, job in enumerate([(), *page]):
            prefix = f'profileset."row{i}"+='
            overrides = requested[job].values() if job else [equipped["neck"]]
            extra.extend(prefix + x for x in overrides)
            extra.append(prefix + f"json2=row{i}.json")
        with execute(binary, out, lines + options + extra, True) as path:
            parent = json.loads((path / "report.json").read_bytes())
            if (
                evaluate(parent, equipped, None) != baseline
                or parent["sim"]["options"]["seed"] != final_seed
            ):
                raise ValueError("profileset parent drift")
            rows = parent["sim"]["profilesets"]["results"]
            by_name = {r["name"]: r for r in rows}
            if len(rows) != len(by_name) or len(rows) != len(page) + 1:
                raise ValueError("missing or duplicate profileset")
            output = {}
            for i, job in enumerate([(), *page]):
                report = json.loads((path / f"row{i}.json").read_bytes())
                sampled = evaluate(
                    report,
                    requested[job] if job else equipped,
                    original if job else None,
                )
                row = by_name[f"row{i}"]
                if (
                    row["iterations"] != n + 1
                    or row["mean"] != sampled["dps"]
                    or row["mean_stddev"] != sampled["se"]
                ):
                    raise ValueError("profileset score mismatch")
                if job:
                    output[job] = sampled
                elif (
                    sampled != baseline
                    or report["sim"]["options"]["seed"] != final_seed
                ):
                    raise ValueError("profileset child seed drift")
            return output

    size = batch_width(len(jobs), workers, balance)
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
            baseline, original, _ = control()

        def save(part):
            for job, value in part.items():
                scores[job] = dict(value, base=baseline["dps"])
                print(json.dumps(dict(commands=job, **scores[job])), file=f)
            f.flush()

        save({(): baseline})
        if batch:
            pages = [jobs[i : i + size] for i in range(0, len(jobs), size)]
            rest = pool.map(group, pages)
        else:
            rest = pool.map(single, jobs[len(early) :])
            for job, future in early.items():
                save({job: evaluate(future.result(), requested[job], original)})
        for part in rest:
            save(part)
    tmp.rename(out / "scores.jsonl")
    return scores


def screen(root, out, commands, n, seed, workers, *, balance=False):
    return run(root, out, commands, n, seed, workers, True, balance=balance)


def confirm(root, out, commands, n, seed, workers, *, overlap=False):
    return run(root, out, commands, n, seed, workers, False, overlap=overlap)
