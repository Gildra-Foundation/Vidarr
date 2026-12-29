"""Verify the stored jobs against the published outputs and the final eligibility rule."""

import csv
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import sys
from record import BASE, cases

sys.path.insert(0, str(BASE / "focus-market"))
from review import compare, need


def published(realm):
    if realm == 1151:
        folder = BASE / "enrage-market/jobs/enrage-0/actors"
        actors = json.loads((folder / "plate-11.json").read_bytes())
        meta = json.loads((folder / "resources.jsonl").read_bytes())
        for row, decision in zip(actors, meta["complete"]["jobs"], strict=True):
            need(row.pop("summary") == decision, "old decision")
        return dict(
            actors=actors, resources=meta["resources"], complete=meta["complete"]
        )
    reg = "eu" if realm in (1403, 1925) else "us"
    if realm in (1403, 127):
        path = BASE / f"enrage-scale/runs/enrage-{reg}.json"
    else:
        path = BASE / f"enrage-market/jobs/enrage-0/holdout/plate-{reg}.json"
    return json.loads(path.read_bytes())


def load(out, times, method, realm, names, seed, n):
    raw = (out / f"{method}-{realm}.json").read_bytes()
    costs = [t for t in times if t["method"] == method and int(t["realm"]) == realm]
    need([t["trial"] for t in costs] == ["0", "1", "2"], realm)
    need(
        all(
            t["digest"] == sha256(raw).hexdigest()
            and int(t["seed"]) == seed
            and int(t["profiles"]) == len(names)
            and int(t["groups"]) == n
            for t in costs
        ),
        realm,
    )
    doc = json.loads(raw)
    if method == "full":
        need(doc == published(realm), "prior replay")
    actors = doc["actors"]
    for row, decision in zip(actors, doc["complete"]["jobs"], strict=True):
        row["summary"] = decision
    resources = doc["resources"]
    work = 0
    pending = [i for i, row in enumerate(actors) if "final" in row]
    need(pending == [i for i, v in enumerate(resources["final_workers"]) if v], realm)
    for i, b in zip(pending, resources["final_batches"], strict=True):
        size = len(actors[i]["final"]["ranking"])
        need(
            b["jobs"] == [i]
            and b["before"] == b["candidates"] == size
            and b["vector_groups"] == 8192 * size,
            realm,
        )
        need(
            b["workers"] == resources["final_workers"][i]
            and b["reserved_bytes"] + resources["shared_bytes"]
            <= resources["limit_bytes"]
            == 192 << 20,
            realm,
        )
        work += b["vector_groups"]
    wall = [float(c["wall_s"]) for c in costs]
    cpu = [float(c["user_s"]) + float(c["sys_s"]) for c in costs]
    usage = [
        median(wall),
        min(wall),
        max(wall),
        median(cpu),
        max(int(c["rss_kib"]) for c in costs) / 1024,
    ]
    return doc, work, usage


def audit(out, checker=compare):
    times = list(csv.DictReader((out / "time.csv").read_text().splitlines()))
    need(len(times) == 30, "run count")
    rows = []
    work = [0, 0]
    totals = [[], []]
    count = 0
    for job, names, seed, n in cases():
        realm = int(job.split("/")[1])
        runs = [load(out, times, m, realm, names, seed, n) for m in ("full", "focus")]
        old, new = [p[0] for p in runs]
        need(
            old["resources"]
            == dict(new["resources"], final_batches=old["resources"]["final_batches"]),
            realm,
        )
        need(new["complete"]["complete_market"] is False, realm)
        for a, b in zip(old["actors"], new["actors"], strict=True):
            count += 1
            r = checker(a, b, n, 8192, seed)
            if r:
                rows.append(r)
        for i, (_, w, usage) in enumerate(runs):
            work[i] += w
            totals[i].append((realm, *usage))
    return rows, work, totals, count


def summary(rows, work, totals, count):
    print("actors", count, "final", len(rows), "full", work[0], "focused", work[1])
    print(
        "retained",
        sum(r["retained"] for r in rows),
        "out of",
        sum(r["before"] for r in rows),
    )
    for k in ("change", "missing", "unresolved_before", "unresolved"):
        print(k, sum(r[k] for r in rows))
    print("realm method median_s min_s max_s median_CPU_s peak_MiB")
    for a, b in zip(*totals, strict=True):
        for method, row in zip(("full", "focus"), (a, b)):
            print(row[0], method, *(f"{x:.4f}" for x in row[1:]))
    for method, s in zip(("full", "focus"), totals):
        print(
            method,
            "sum medians wall CPU",
            *(f"{sum(x[j] for x in s):.4f}" for j in (1, 4)),
        )


if __name__ == "__main__":
    result = audit(Path(sys.argv[1]))
    if len(sys.argv) > 2:
        summary(*result)
    else:
        writer = csv.DictWriter(sys.stdout, result[0][0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(result[0])
