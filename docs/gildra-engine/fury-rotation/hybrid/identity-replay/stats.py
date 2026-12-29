"""Aggregate independent comparisons once, irrespective of timing repetitions."""

import csv
from math import hypot
from pathlib import Path
from statistics import median, mean
import sys
import compare as c

HERE = Path(__file__).resolve().parent


def timing(rows):
    elapsed = [float(t["wall_s"]) for t in rows]
    cpu = [float(t["user_s"]) + float(t["sys_s"]) for t in rows]
    rss = [int(t["rss_kib"]) / 1024 for t in rows]
    c.require(all(v > 0 for v in elapsed + cpu + rss), "cost")
    return [median(elapsed), min(elapsed), max(elapsed), median(cpu), max(rss)]


def report(folder):
    precision = folder / "precision"
    short, long = c.read_runs(precision)
    cases = c.table(c.INPUT / "cases.csv")
    comparison = c.table(folder / "precision.csv")
    timings = c.table(precision / "time.csv")
    c.require(len(timings) == 6, "repeat counts")
    passing = []
    gaps = []
    paired = []
    for case, a, b, summary in zip(cases, short, long, comparison, strict=True):
        c.require(
            summary == {k: str(v) for k, v in c.summarize(case, a, b).items()}
            and a["frozen"]["groups"] == 4096,
            "comparison",
        )
        control = {v["index"]: v for v in b["control"]["ranking"]}
        final = a[a["summary"]["stage"]]["ranking"]
        picks = a["frozen"]["predictions"]
        leader = final[0]["index"]
        purchase = next(r["index"] for r in final if r["index"] != 0)
        passing.append(
            (purchase == int(summary["control_purchase"]), leader == picks[0]["index"])
        )
        for score in final:
            i = score["index"]
            other = control[i]
            combined = hypot(score["se"], other["se"])
            gap = abs(score["gain_pct"] - other["gain_pct"])
            deviation = abs(score["dps"] - other["dps"])
            if i:
                gaps.append(gap)
            paired.append(
                [
                    case["profile"],
                    i,
                    *score["lots"],
                    score["price"],
                    score["dps"],
                    score["se"],
                    other["dps"],
                    other["se"],
                    100 * deviation / other["dps"],
                    combined,
                    score["gain_pct"],
                    other["gain_pct"],
                    gap,
                    hypot(score["se_pp"], other["se_pp"]),
                ]
            )
    if len(sys.argv) > 1 and sys.argv[1] == "pairs":
        out = csv.writer(sys.stdout, lineterminator="\n")
        out.writerow(
            "profile index head chest price dps se control_dps control_se abs_pct combined_se gain_pp control_gain_pp abs_pp combined_se_pp".split()
        )
        out.writerows(paired)
        return
    c.require(len(paired) == 96 and len(gaps) == 80, "pairs")
    coverage = c.table(folder / "coverage.csv")

    def count(rows, names):
        for k in names.split():
            print(k, sum(int(v[k]) for v in rows))

    print("Queue at 32 groups")
    count(coverage, "rows actors head chest feasible unique checked refined unresolved")
    print("Comparisons at 4096 groups")
    count(
        comparison,
        "unique outsiders outside_contenders top5_purchase top5_with_keep leader_match unresolved matched_purchases",
    )
    print("same best purchase", sum(v[0] for v in passing))
    print("final leader equals first prediction", sum(v[1] for v in passing))
    print("kept", sum(v["summary"]["no_purchase"] for v in short))
    print(
        "multiple control contenders",
        sum(int(x["control_contenders"]) > 1 for x in comparison),
    )
    print("maximum control regret pp", max(float(x["regret_pp"]) for x in comparison))
    print(
        "maximum outsider vs chosen pp",
        max(float(x["outside_vs_choice_pp"]) for x in comparison),
    )
    print("mean and max absolute gain deviation pp", mean(gaps), max(gaps))
    print(
        "mean and max absolute DPS deviation %",
        mean(x[9] for x in paired),
        max(x[9] for x in paired),
    )
    print("max se per prediction DPS", max(x[6] for x in paired))
    print(
        "gain gaps above two combined SE",
        sum(x[13] > 2 * x[14] for x in paired if x[1]),
    )
    print(
        "DPS gaps above two combined SE",
        sum(abs(x[5] - x[7]) > 2 * x[10] for x in paired),
    )
    print("schedule count median_s min_s max_s CPU_median_s peak_MiB")

    def cost(label, t):
        data = timing(t)
        print(label, len(t), *(f"{v:.4f}" for v in data))
        return data

    for run in c.table(folder / "coverage/time.csv"):
        cost("queue-" + run["resident"], [run])
    first = cost("plate", timings[::2])
    second = cost("control", timings[1::2])
    print("median ratio wall CPU", second[0] / first[0], second[3] / first[3])


if __name__ == "__main__":
    report(HERE)
