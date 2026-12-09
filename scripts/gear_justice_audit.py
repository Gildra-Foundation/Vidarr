"""Reconcile proc counters, immutable score mappings and real DEV trinket searches."""
import argparse
from collections import Counter
import json
import itertools
import math
from pathlib import Path

from gear_regen_audit import read, require, pinned
from gear_utility_audit import coverage
from gear_utility_extra import NEW as OLD

NEW = "6f0030e3ecb6dde84c4107c6cbc6ebc8079ab179"
PREVIOUS = (
    ("forever-coverage", "45a5bdd14effd76ca29ce7391b9ba6cddfd7329b1eff52e104204b3fdcf5e214"),
    ("remaining", "dccce931440d00f8641dde99625683384f507ff4f47103dbcc5abbf3d06af614"),
)
SPECS = ("rogue-combat", "warrior-fury", "paladin-retribution")
LOOT = ("warrior-fury-12", "rogue-combat-12", "paladin-retribution-13",
        "warrior-fury-13", "paladin-retribution-12", "rogue-combat-13")
STATES = ("fury-empty", "combat-empty", "ret-empty", "fury-swap", "ret-swap")
OTHER = ("seal", "seal-ret", "spirit", "gloves", "treads", "treads-fury", "duration", "belt")


FILES = {
    "native-justice": "f526b09ecb2e388a3b028912210351331e9d4bfca19c2872f8ad3456a0733a3b",
    "summary": "5ccf1932c3b55a0cca8012f5f6d8a645e88aeb4191b8768666252814f9120a50",
    "trinket/native-justice-swaps": "ac88119f657b6a77116e2f5313676ee835a59611ae809fe4dc18253db9c71e14",
    "trinket/swaps": "05443764388fdb8752ded688fb65a1dae7afe79dbb51ba771c3592f02053b414",
    "trinket/reference": "f1ec36a2a0c6359ad7578a47cd049bf435fe72ffcc5797c62c3270a354294cc9",
    "trinket/precision": "c5ac2145400bc4e1d7d62349148411c8fe714d9d311a2123650ae23503768881",
    "trinket/preview": "0c6eef688ca3c40a38fc8c237140c234d3d2b5b32a0cb16ef87198ca5b07429e",
    "trinket/domain": "64489cba3e58c87e4b5cf1e306c748419ef08ba5fa00c7d081d461ebe1079b46",
    "regen": "e8c7f1e104309cb62cae915a3b84e7da58593d5b7ff73b92387bc5655895807f",
    "passive-ranged": "60d08d873d11f4403e311a7d801a9748b280f61f3ed43d7b7db548c002f902aa",
    "ranged-errors": "cb88bb069d5a669b4d535cb590d2e7bd77c2d91b9f22140c9f26127bcd940e35",
    "results/druid-balance": "95da4dfa39a29a6342f5dee6f95eb37ef7ac1b2bda2ece98edd91e9f779b8203",
    "results/hunter-marksmanship": "7b4fca0f442259aa4f189151981f87ae02504dac3428dc08cc17f39b507c7896",
    "results/mage-fire": "02b3c5b13dc72428e9cfe3acef2d0a1c2a30ccd8d24db8590786aec7856a1d1a",
    "results/paladin-retribution": "87d1de4561bfbc09a59113ae7e32f6fa80267978cde294cc163ee66f82283818",
    "results/priest-shadow": "f17bb84edccb6eb5e72b0e43f255229e34815dffa4142204fc231b378bdb973e",
    "results/rogue-combat": "553f1f1b18faddfc7443178c0f69d5bb10d2ba99e3fa09e1e77a407c05dfaabf",
    "results/shaman-elemental": "93f093ae688bc0147ade92f86e4899adeceea04eb1efa825157575942e54f333",
    "results/warlock-destruction": "aa68433b27dbe57655b7b8b59ca9407509ef26aa800322acdf3c234eae3032e9",
    "results/warrior-fury": "a2fcff384e727fbba04c68ebb850676b8846ee9f3107920af7a7a0d1eaf05ef6",
    "results/warrior-fury-orc-control": "f5640475f3360c459227c5f9d5460946eb274563bcd9872ca74372dc0859e31b",
}


def measured(root):
    for name, sha in FILES.items():
        pinned(root / (name + ".json"), sha)
    table = read(root, "native-justice")
    summary = read(root, "summary")
    require(len(summary) == 10 and set(SPECS) <= summary.keys(), "Missing presets")
    locked, counts = [], Counter()
    limits = {}
    for kind, field, size in (("regen", "losses", 51), ("passive-ranged", "attempts", 7)):
        controls = read(root, kind)[field]
        require(len(controls) == size, "Incomplete counter probes")
        for spec, ident, slot, trial, result, starts, events in controls:
            require(starts == 750 and events == 0, "Invalid assumptions after proc change")
            limits[kind, spec, ident, slot] = (trial, result)
    for spec, meta in summary.items():
        data = read(root, "results/" + spec)
        active = spec in (*SPECS, "warrior-fury-orc-control")
        require(data[0]["kind"] == "base" and len(data) == meta["trials"] and
                all(meta[k] == data[0][k] for k in ("oldDps", "newDps")), "Wrong baseline")
        require(all(meta[k] == sum(r[k] for r in data) for k in ("rolls", "hits", "blocked")),
                "Incorrect counter totals")
        if active:
            ap = meta["attackPower"]
            require(data[1]["kind"] == "removed" and math.isclose(ap["current"]-ap["removed"], 12)
                    and math.isclose(ap["previous"]-ap["current"], 8), "Wrong attack power")
        for i, row in enumerate(data):
            proc = active and i != 1
            require(proc == (row["previous"] != row["current"]), "Did not isolate the proc")
            rolls, hits = row["rolls"], row["hits"]
            require((rolls >= 10000 and 0 < hits < rolls and
                     abs(hits - .01*rolls) <= 5*math.sqrt(.0099*rolls)) if proc else
                    rolls == hits == row["blocked"] == 0 and row["oldDps"] == row["newDps"],
                    "Unverified trigger frequency")
            if row["id"]:
                key = (row["kind"], spec, row["id"], row["slot"])
                if row["kind"] in ("regen", "passive-ranged"):
                    require(limits.pop(key, None) == (row["trial"], row["current"]), "Probe drift")
                counts[row["kind"]] += 1
                locked.append([*key[1:], row["trial"], row["previous"], row["current"]])
    require(not limits and sorted(locked) == table["rows"] and
            counts == {"regen": 51, "utility": 76, "passive-ranged": 7, "piercing": 51},
            "Incomplete remeasurement")
    swaps = read(root, "trinket/native-justice-swaps")
    sample = read(root, "trinket/swaps")
    keys = [(r["spec"], r["slot"], r["old"]) for r in sample]
    require(len(keys) == 18 and keys == [tuple(r[:3]) for r in swaps["rows"]] and
            set(keys) == set(itertools.product(SPECS, ("trinket1", "trinket2"), (0, 273298, 274615))),
            "Trinket slot or starting state missing")
    require(all(r["rolls"] >= 10000 and 0 < r["hits"] < r["rolls"] and r["after"] > r["before"]
                for r in sample), "Missing positive control")
    precision = read(root, "trinket/precision")
    require([r["n"] for r in precision] == [750, 2500, 2500, 2500, 7500] and
            [r["seed"] for r in precision[:-1]] == [3241701, 6399021, 6401521, 6404021]
            and precision[-1]["seeds"] == [r["seed"] for r in precision[1:4]],
            "Incorrect paired batches")
    for result in precision:
        off, effect, on = result["dps"]
        for k, expected in (("proc", effect-off), ("ap", on-effect), ("total", on-off)):
            require(math.isclose(result[k]["dpsPerUnit"], expected, abs_tol=1e-8)
                    and result[k]["standardError"] > 0, "Inconsistent component gain")
    for k in ("proc", "ap", "total"):
        n = precision[-1]["n"]
        mu = precision[-1][k]["dpsPerUnit"]
        ss = sum((r["n"]-1)*r["n"]*r[k]["standardError"]**2 +
                 r["n"]*(r[k]["dpsPerUnit"]-mu)**2 for r in precision[1:4])
        require(math.isclose(mu, sum(r[k]["dpsPerUnit"] for r in precision[1:4])/3)
                and math.isclose(precision[-1][k]["standardError"], math.sqrt(ss/(n*(n-1)))),
                "Incorrect pooled precision")
    require(precision[0]["total"]["dpsPerUnit"] < 1.96*precision[0]["total"]["standardError"]
            and precision[-1]["total"]["dpsPerUnit"] > 1.96*precision[-1]["total"]["standardError"],
            "Unexpected precision comparison")
    return {(r["spec"], r["slot"], r["old"]): r for r in sample}


def replays(root):
    domain = {}
    for spec in SPECS:
        rows = read(root, "results/" + spec)
        for row in rows[2:]:
            domain[spec, row["id"], row["slot"]] = (row["newDps"], rows[0]["newDps"])
    for group in ("a", "b"):
        lines = (root / f"placements-{group}.jsonl").read_text().splitlines()
        for line in lines:
            entry = json.loads(line)
            spec, slot, ident = entry["spec"], entry["slot"], entry["id"]
            key = spec, ident, slot
            require(key in domain, "Duplicate or unknown placement")
            expected, base = domain.pop(key)
            reason, result = entry["declined"], entry["result"]
            require(reason in (None, "Unverified set definition or equipment", "Set bonus cannot be excluded")
                    and result["emptySlots"] == ([slot] if reason or slot == "ranged" else []) and result["changes"] == {slot: ident}
                    and result["preset"] == spec and result["dps"] == expected
                    and (reason or result["baseline"] == base) and result["iterations"] == 750
                    and result["standardError"] >= 0 and result["duration"] == 120
                    and abs(result["dps"]-result["baseline"]-result["gain"]) < 1e-8, "Unexpected replay")
    require(not domain, "Missing eligibility replays")


def compare(root, key):
    a, b = [read(root, phase + "/" + key) for phase in ("before", "after")]
    require(a["revision"] == OLD and b["revision"] == NEW and b["domainExhausted"]
            and b["simulationFights"] == 750*b["scored"] and a["mode"] == "full"
            and {k:v for k,v in a.items() if k not in ("revision","native")} ==
                {k:v for k,v in b.items() if k not in ("revision","native")}, "Primary search changed")
    return a, b


def live(root, samples):
    for phase in ("before", "after", "final"):
        snap = read(root, "smoke-" + phase)
        require(snap["foreverWorker"] == (OLD if phase == "before" else NEW) and
                snap["origin"] == "https://dev.wowarcana.com" and snap["webImage"] == "wowarcana-dev-web:d5ed2d346"
                and snap["unverifiedRaidRequest"] == 400 and snap["guestSaved"] == 0 and
                all(snap[k] == "healthy" for k in ("web","edge","api","simulation","postgres","forever-market")),
                "Wrong DEV deployment")
    jobs = {}
    for key, replay in zip(OTHER, read(root, "after/replay"), strict=True):
        a, b = compare(root, key)
        require(replay["case"] == key and replay["gain"] == b["bestDps"]["gain"] and b["scored"] == 2 and
                (a.get("native") == b.get("native")) == (key in ("spirit", "gloves", "duration")) and
                replay["previous"] == a.get("native", {}).get("gain") and
                replay["current"] == b.get("native", {}).get("gain"), "Preset replay changed")
        jobs[key] = b
    pool = read(root, "trinket/reference")
    preview = {row["name"]: row for row in read(root, "trinket/preview")}
    combos = dict(read(root, "trinket/domain"))
    for key in LOOT:
        a, b = compare(root/"trinket", key)
        domain, winner = pool[key], b["bestDps"]
        trials = domain["trials"]
        require(b["scored"] == 1+len(trials) and abs(domain["baseline"]-b["baselineDps"]) < 1e-8 and
                trials.keys() == ({"11810", "11819", "11832"} if key == LOOT[-1] else
                                  {"11810", "11819", "11832", "11815"}), "Unexpected candidate set")
        possibilities = combos[key]
        require(sum(mode == "scored" for _, mode in possibilities) == b["scored"]
                and sum(mode == "illegal" for _, mode in possibilities) == 1
                and all(mode in ("illegal", "scored") for _, mode in possibilities), "Wrong search accounting")
        valid = [i for i, r in trials.items() if r["gain"] > 1.96*r["error"]]
        if key == LOOT[-1]:
            require(not valid and not winner["changes"] and not winner["gain"] and "native" not in b,
                    "Duplicate unique item")
            continue
        spec, index = key.rsplit("-", 1)
        slot = "trinket" + str(int(index)-11)
        swap, = winner["changes"]
        sample = samples[spec, slot, swap["oldItem"].get("id", 0)]
        result = b["native"]
        require(result == preview[key]["matched"] and preview[key]["rejected"] == 5,
                "Pre-deployment replay mismatch")
        require(a.get("native") == {"unsupported": True} and max(valid, key=lambda i: trials[i]["dps"]) == "11815"
                and swap["item"] == {"id": 11815} and [s["npcId"] for s in swap["sources"]] == [9019]
                and abs(winner["gain"]-trials["11815"]["gain"]) < 1e-8
                and abs(winner["gainStandardError"]-trials["11815"]["error"]) < 1e-8
                and result["changes"] == {slot: 11815} and result["preset"] == spec and
                result["baseline"] == sample["before"] and result["dps"] == sample["after"] and
                abs(result["dps"]-result["baseline"]-result["gain"]) < 1e-8, "Unexpected trinket result")
        jobs[key] = b
    for prefix, states, names in (("forever-justice", STATES, LOOT[:-1]),
                                  ("forever-utility-extra", OTHER[:3]+OTHER[4:6], OTHER[:3]+OTHER[4:6])):
        for state, name, job in zip(states, names, read(root, "ui/"+prefix+"-dev"), strict=True):
            require(job["foreignGuestHTTP"] == 404 and all(job[k] == v for k,v in jobs[name].items()),
                    "Browser response differs")
            rows = job["rows"]
            require(len(rows) == 4 and {(r["lang"], r["width"]) for r in rows} ==
                    set(itertools.product(("ru","en"), (390,1440))), "Incomplete browser matrix")
            for r in rows:
                path = root/"ui"/f'{prefix}-{state}-{r["lang"]}-{r["width"]}.png'
                require(not r["errors"] and not r["overflow"] and not r["clipped"] and
                        "DPS · Δ" in r["line"] and r["profileCaveat"] and r["profileLabel"] and
                        len(r["bosses"]) == 1 and path.stat().st_size > 10000 and
                        path.read_bytes().startswith(b"\x89PNG"), "Invalid browser evidence")


def audit(root, write=False):
    samples = measured(root)
    replays(root)
    live(root, samples)
    # A placement counts once even when verified with several starting items.
    domain = {11815: sorted({f"{spec} / {slot} / дополнительная атака" for spec, slot, _ in samples})}
    coverage(root, domain, write, items=751, placements=1894, previous=PREVIOUS)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    audit(args.root, args.write)
    print("PASS")
