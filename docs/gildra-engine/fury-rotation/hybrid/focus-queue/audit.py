"""Compare decisions and resource accounting on identical market queues."""

import csv
import gzip
from hashlib import sha256
import json
from pathlib import Path
import sys

from run import BASE, F, N, SEED, collect

sys.path.insert(0, str(BASE / "focus-market"))
from review import compare, need


def load(folder, *, enforce_rss=True):
    raw = gzip.decompress((folder / "queue.json.gz").read_bytes())
    rows = json.loads(raw)
    (time,) = csv.DictReader((folder / "time.csv").read_text().splitlines())
    log = json.loads((folder / "resources.jsonl").read_bytes())
    r = log["resources"]
    need(time["digest"] == sha256(raw).hexdigest(), "digest")
    need(
        len(rows) == 224
        and log["complete"]
        == dict(
            complete_market=False,
            scope="fury_plain_head_chest",
            jobs=[row["summary"] for row in rows],
        )
        and r["profiles"] == 16
        and r["preparations"] == r["markets"] == 14
        and r["captures"] == 5
        and r["limit_bytes"] == 192 << 20
        and 0 < int(time["rss_kib"])
        and (not enforce_rss or int(time["rss_kib"]) <= 192 << 10)
        and time["jobs"] == "+".join(str(i) for i in range(14))
        and time["resident"] == "3"
        and time["mode"] == "plate"
        and time["run"] == "0",
        "queue",
    )
    pending = []
    for i, row in enumerate(rows):
        case = collect.CASES[i % 16]
        job = collect.r.JOBS[i // 16]
        a = row["audit"]
        need(f'{a["snapshot"]}/{a["realm"]}/{a["budget"]}' == job, i)
        need(
            row["actor"]["profile_sha256"]
            == a["profile_sha256"]
            == case["sha256"]
            == sha256(collect.PROFILES[i % 16].read_bytes()).hexdigest()
            and row["actor"]["excluded_omnium"] == []
            and row["frozen"]["priority_model"] == "enrage",
            i,
        )
        if "final" in row:
            pending.append(i)
    jobs = []
    work = 0
    before = 0
    grants = [0] * len(rows)
    for batch in r["final_batches"]:
        ids = batch["jobs"]
        count = sum(len(rows[i]["final"]["ranking"]) for i in ids)
        need(
            len({i % 16 for i in ids}) == 1
            and count == batch["before"]
            and 0 < batch["candidates"] <= min(count, 33)
            and batch["vector_groups"] == F * batch["candidates"]
            and 0 < batch["workers"] <= 8
            and batch["reserved_bytes"] == max(r["request_bytes"][i] for i in ids)
            and r["shared_bytes"] + batch["reserved_bytes"] <= r["limit_bytes"],
            ids,
        )
        for i in ids:
            grants[i] = batch["workers"]
        jobs += ids
        work += batch["vector_groups"]
        before += count
    need(sorted(jobs) == pending and grants == r["final_workers"], "dispatch")
    metrics = dict(
        jobs=len(rows),
        finals=len(pending),
        rows=before,
        batches=len(r["final_batches"]),
        vector_groups=work,
        wall_s=round(float(time["wall_s"]), 4),
        cpu_s=round(float(time["user_s"]) + float(time["sys_s"]), 4),
        peak_mib=round(int(time["rss_kib"]) / 1024, 4),
    )
    return rows, r, metrics


def audit(old, new, checker=compare, *, enforce_rss=True):
    a, first, metrics = load(old, enforce_rss=enforce_rss)
    b, last, costs = load(new, enforce_rss=enforce_rss)
    need(
        first
        == dict(
            last,
            final_batches=first["final_batches"],
            final_workers=first["final_workers"],
        ),
        "early work",
    )
    changes = []
    for i, (x, y) in enumerate(zip(a, b, strict=True)):
        result = checker(x, y, N, F, SEED)
        if result is None:
            continue
        changes.append(dict(job=i, snapshot=x["audit"]["snapshot"], **result))
    return changes, [metrics, costs]


def report(changes, metrics, verbose):
    if not verbose:
        writer = csv.DictWriter(sys.stdout, changes[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(changes)
        return
    for method, row in zip(("full", "focus"), metrics, strict=True):
        print(method, *[f"{k}={v}" for k, v in row.items()])
    for k in ("change", "missing", "unresolved_before", "unresolved"):
        print(k, sum(c[k] for c in changes))
    print(
        "different flags",
        *[c["job"] for c in changes if c["unresolved_before"] != c["unresolved"]],
    )


if __name__ == "__main__":
    root = Path(sys.argv[1])
    report(*audit(root / "full", root / "focus"), len(sys.argv) > 2)
