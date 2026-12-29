"""Audit the complete cart universe, denied profile, prior shortlists and paired rankings."""

from collections import Counter
import itertools
import json
from math import hypot
from pathlib import Path
from statistics import mean
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from queue_run import SEEDS, accepted, original, market, need, replay
import audit_market as prior

KIT_COUNTS = {"eu81": (4, 8, 40, 19), "eu90": (7, 9, 65, 30), "us90": (7, 9, 65, 25)}


def enumeration(case, trace, kit, proof, lots, classes):
    key = case["kit"]
    need(trace["rows"] == len(lots) and len(trace["sha256"]) == 64, key)
    slots = {s: [(0, 0, proof[s]["source"]["plain"]["stats"])] for s in ("head", "chest")}
    seen = set()
    for lot, item, price, quantity, mask, slot, plain in trace["offers"]:
        need(
            lot not in seen
            and item == lots[lot]["item"]["id"]
            and quantity == 1
            and mask == {"head": 1, "chest": 8}[slot]
            and plain["weapon"] is None,
            key,
        )
        seen.add(lot)
        slots[slot].append((lot, price, plain["stats"]))
        replay.check_cart(
            dict(index=1, price=price, lots=[lot, 0] if slot == "head" else [0, lot]),
            lots,
            classes,
            key,
        )
    heads, chests = slots.values()
    affordable = 0
    carts = {}
    for (h, p, a), (c, q, b) in itertools.product(heads, chests):
        if p + q > int(replay.BUDGET):
            continue
        affordable += 1
        stats = tuple(
            t - x - y + i + j
            for t, x, y, i, j in zip(kit["stats"], heads[0][2], chests[0][2], a, b, strict=True)
        )
        candidate = (p + q, h, c)
        carts[stats] = min(candidate, carts.get(stats, candidate))
    need((len(heads) - 1, len(chests) - 1, affordable, len(carts)) == KIT_COUNTS[key], key)
    return sorted((cart, stats) for stats, cart in carts.items())


def describe(case, carts):
    names = ["crit", "haste", "mastery", "vers"]
    for i, ((price, head, chest), stats) in enumerate(carts):
        row = dict(
            profile=case["profile"],
            kit=case["kit"],
            index=i,
            head=head,
            chest=chest,
            price=price,
            **dict(zip(["str", "armor", *names], stats, strict=True)),
        )
        if case["race"] == "maghar_orc":
            ratings = stats[-4:]
            a, b, c, _ = sorted(range(4), key=ratings.__getitem__, reverse=True)
            gap = ratings[b] - ratings[c]
            row.update(gap=gap, pair="+".join(sorted([names[a], names[b]])) if gap else "ambiguous")
        else:
            row.update(gap="", pair="")
        yield row


def refusals(fail, case):
    need(
        fail["case"] == case and set(fail["runs"]) == {"audit", "plate", "control"}, "refusal input"
    )
    for mode, run in fail["runs"].items():
        need(
            run["status"] == 1
            and "Stats" in run["error"]
            and run["complete"] is False
            and "actor.json" in run["files"]
            and not any(
                k in run["files"] for k in ("checked.json", "refined.json", "control.json")
            ),
            mode,
        )


def audit(folder, records, rejected):
    data, logs = prior.raw(folder)
    base = replay.BASE
    kits = json.loads((base / "independent-gear/kits.json").read_bytes())
    proofs = {
        x["key"]: x["proof"]
        for g in json.loads((base / "independent-gear/scan.json").read_bytes())
        for x in g
        if "key" in x
    }
    trace = replay.inventory("party-intake/rows.csv")
    shape = replay.inventory("party-prepared/markets.csv")
    digest, lots, classes = replay.market()
    summary, intervals, universes, initial = [], [], [], []
    need(len(set(SEEDS.values())) == 4, "seeds")
    with TemporaryDirectory() as work, patch.object(replay, "INPUT", Path(work)):
        denied = list(original(Path(work)))[-1]
        refusals(rejected, denied)
        need(rejected["trace"] == records[2]["trace"], "same eu90 raw offers")
        for i, (case, record) in enumerate(zip(accepted(Path(work)), records, strict=True)):
            key, kit = case["profile"], case["kit"]
            plate, control = data["plate"][i], data["control"][i]
            replay.check_input(case, plate, kits[kit], proofs[kit], digest, len(lots), trace, shape)
            need(
                record["profile_sha256"] == case["sha256"] and record["frozen"] == plate["frozen"],
                key,
            )
            ref = (
                replay.SNAPSHOT,
                replay.REALM,
                "BloodElf81" if case["level"] == "81" else "Dwarf90",
            )
            need(record["trace"]["decisions"] == trace[ref]["sha256"], "all lot decisions")
            carts = enumeration(case, record["trace"], kits[kit], proofs[kit], lots, classes)
            need(
                [c for c, _ in carts]
                == [
                    (r["price"], *r["lots"])
                    for r in sorted(control["control"]["ranking"], key=lambda r: r["index"])
                ],
                key,
            )
            variants = list(describe(case, carts))
            need(all(v["pair"] != "ambiguous" for v in variants), key)
            universes.extend(variants)
            if kit == "eu90":
                tied = list(describe(denied, carts))
                need(
                    [
                        (v["head"], v["chest"], v["crit"], v["haste"], v["mastery"], v["vers"])
                        for v in tied
                        if v["pair"] == "ambiguous"
                    ]
                    == [(1860761620, 0, 445, 226, 275, 275)],
                    "eu90 ambiguity",
                )
                universes.extend(tied)
                # Streamed selection orders purchases by stat vector. Full control
                # orders them by price and lot IDs. Neither failure index counts equipped.
                (bad,) = [v for v in tied if v["pair"] == "ambiguous"]
                ordered = carts[1:]
                streamed = sorted(ordered, key=lambda x: x[1])
                for mode, run in rejected["runs"].items():
                    order = ordered if mode == "control" else streamed
                    index = order.index(carts[bad["index"]])
                    need(
                        f"Candidate {{ index: {index}, source: Formula(Stats) }}" in run["error"],
                        "failure index " + mode,
                    )
            scores = {}
            for label in ("plate", "deep_a", "deep_b"):
                _, seed, n = market.TRIALS[label]
                row = data[label][i]
                need(row["frozen"] == dict(record["frozen"], seed=seed, groups=n), key)
                scores[label] = prior.check_scores(key, row, control, label, lots, classes)
            left, right = scores["plate"], control["control"]["ranking"]
            a, b = scores["deep_a"], scores["deep_b"]
            summary.append(
                dict(
                    **replay.summarize(case, plate, control),
                    sha256=case["sha256"],
                    dps=left[0]["dps"],
                    control_dps=right[0]["dps"],
                    leader_gap_pct=100 * (left[0]["dps"] / right[0]["dps"] - 1),
                    deep_a=a[0]["index"],
                    deep_b=b[0]["index"],
                    deep_unresolved=sum(
                        data[k][i]["summary"]["unresolved"] for k in ("deep_a", "deep_b")
                    ),
                )
            )
            intervals.extend(prior.pairs(key, "plate_control", left, right))
            intervals.extend(prior.pairs(key, "deep_a_b", a, b))
            initial.extend(prior.pairs(key, "plate_control", plate["checked"]["ranking"], right))
            initial.extend(
                prior.pairs(
                    key,
                    "deep_a_b",
                    data["deep_a"][i]["checked"]["ranking"],
                    data["deep_b"][i]["checked"]["ranking"],
                )
            )
    return summary, intervals, logs, universes, initial


def contrasts(root, summary):
    # Descriptive comparison only. Preserve both actual unresolved flags.
    a, b = (json.loads((root / "runs" / f"{k}.json").read_bytes()) for k in ("deep_a", "deep_b"))
    for left, right, row in zip(a, b, summary, strict=True):
        if left["summary"]["leader"] != right["summary"]["leader"]:
            continue
        x, y = (v[v["summary"]["stage"]] for v in (left, right))
        peers = {r["index"]: r["vs_leader"] for r in y["ranking"]}
        for r in x["ranking"][1:]:
            p, q = r["vs_leader"], peers[r["index"]]
            delta = (p["delta_dps"] + q["delta_dps"]) / 2
            se = hypot(p["se_dps"], q["se_dps"]) / 2
            yield dict(
                profile=row["profile"],
                leader=p["index"],
                challenger=r["index"],
                groups_a=x["groups"],
                groups_b=y["groups"],
                delta_dps=delta,
                se_dps=se,
                upper_3_2se_dps=delta + 3.2 * se,
            )


def inspect(root, out):
    frozen = json.loads((root / "frozen.json").read_bytes())
    denied = json.loads((root / "rejected.json").read_bytes())
    result = audit(root / "runs", frozen, denied)
    prior.write_csv(out / "carts.csv", result[3])
    prior.write_csv(out / "initial.csv", result[4])
    prior.write_csv(out / "contrasts.csv", list(contrasts(root, result[0])))
    with patch.object(prior, "audit", return_value=result[:3]):
        prior.report(root / "runs", out)
    for label, profiles in (("primary", result[0][:3]), ("additional", result[0][3:])):
        names = {p["profile"] for p in profiles}
        for series in ("plate_control", "deep_a_b"):
            rows = [
                r
                for r in result[1]
                if r["index"] and r["series"] == series and r["profile"] in names
            ]
            errors = [abs(r["delta_pp"]) for r in rows]
            print(
                label,
                series,
                len(errors),
                "MAE",
                round(mean(errors), 6),
                "max",
                round(max(errors), 6),
                "over_0.2",
                sum(e > 0.2 for e in errors),
                "outside_95",
                sum(r["outside"] for r in rows),
            )
    for label in ("plate_control", "deep_a_b"):
        rows = [r for r in result[4] if r["series"] == label and r["index"]]
        errors = [abs(r["delta_pp"]) for r in rows]
        print(
            "initial",
            label,
            len(errors),
            "MAE",
            round(mean(errors), 6),
            "max",
            round(max(errors), 6),
            "over_0.2",
            sum(e > 0.2 for e in errors),
            "outside_95",
            sum(r["outside"] for r in rows),
        )
    for kit in KIT_COUNTS:
        rows = [v for v in result[3] if v["kit"] == kit and v["pair"]]
        print(
            kit,
            "minimum gap",
            min(r["gap"] for r in rows),
            "pairs",
            dict(Counter(r["pair"] for r in rows)),
        )
    print("refused eu90 Mag'har on ambiguous purchase, audit plate control")


if __name__ == "__main__":
    inspect(Path(sys.argv[1]), Path(sys.argv[2]))
