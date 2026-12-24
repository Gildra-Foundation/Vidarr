"""Reproduce the native single-target shot clock, including queued casts."""

from decimal import Decimal
import json
import re
from pathlib import Path
import subprocess
import sys
import tempfile
from marks_batch import (
    profile,
    CHANNELS,
    BUILDS,
    LOCK,
    TENSILE,
    FIRE,
    QUIVER,
    AIM,
    WITH_EXPLOSIVE,
    EXECUTE,
    FINISH,
    BLEEDS,
    CHAKRAM,
    WITH_ARMAMENTS,
    WITH_MOON,
    WITH_STARS,
    controls,
)
from marks_reference import HIT, SPEND


def trace(sim, build, haste, yards, seconds):
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "fight.json"
        log = subprocess.check_output(
            [
                sim,
                *profile(build),
                f"gear_haste_rating={haste}",
                f"max_time={seconds}",
                f"distance={yards}",
                *(["channel_lag=0"] if build in CHANNELS else []),
                *(["default_aura_delay_stddev=0"] if build in WITH_STARS else []),
                "debug=1",
                f"json2={report}",
            ],
            text=True,
        )
        doc = json.loads(report.read_text())
    p = doc["sim"]["players"][0]
    hits = HIT.findall(log)
    residual = []
    if build in BLEEDS:
        residual = re.findall(
            r"^([0-9.]+) Player 'Marks' Action 'master_marksman' \(269576\) ticks .*? on Enemy 'Fluffy_Pillow' for ([0-9.]+) physical damage \(hit\)$",
            log,
            re.M,
        )
        if not residual:
            raise ValueError("Missing residual ticks")
    armaments = []
    if build in WITH_ARMAMENTS:
        armaments = re.findall(
            r"^([0-9.]+) Player 'Marks' Action 'sanctified_armaments' \(1253836\) ticks .*? on Enemy 'Fluffy_Pillow' for ([0-9.]+) arcane damage \(hit\)$",
            log,
            re.M,
        )
        if not armaments:
            raise ValueError("Missing Sanctified Armaments ticks")
    if build in WITH_EXPLOSIVE:
        hits.extend(
            re.findall(
                r"^([0-9.]+) Player 'Marks' Action 'explosive_shot' \((212431)\) ticks .*? on Enemy 'Fluffy_Pillow' for ([0-9.]+) fire damage \((hit|crit)\)$",
                log,
                re.M,
            )
        )
    if (
        doc["git_revision"] != "18428cd"
        or p["talents"] != BUILDS[build]
        or abs(
            (
                sum(float(x[2]) for x in hits)
                + sum(float(v) for _, v in residual + armaments)
            )
            / seconds
            - p["collected_data"]["dps"]["mean"]
        )
        > 1e-4
    ):
        raise ValueError("Invalid trace")
    events = []
    if armaments:
        applications = re.findall(
            r"^([0-9.]+) Marks sanctified_armaments residual_action delay_event_execute target=Fluffy_Pillow amount=([0-9.]+)",
            log,
            re.M,
        )
        expected = [
            (int(Decimal(t) * 1000) + 30, float(a) * 0.25)
            for t, k, a, _ in hits
            if k == "257045" and int(Decimal(t) * 1000) + 30 < seconds * 1000
        ]
        for (t, a), (when, amount) in zip(applications, expected, strict=True):
            if int(Decimal(t) * 1000) != when or abs(float(a) - amount) > 1e-6:
                raise ValueError("Unexpected Rapid Fire contribution")
            events.append((when, "h" + a))
        for t, a in armaments:
            events.append((int(Decimal(t) * 1000), "u" + a))
    if build in WITH_STARS:
        for t, count in re.findall(
            r"^([0-9.]+) Player 'Marks' gains Buff 'stargazer' \(1253750\) \(stacks=(\d+)\)",
            log,
            re.M,
        ):
            events.append((int(Decimal(t) * 1000), "g" + count))
    if build in WITH_MOON:
        grants = re.findall(r"^([0-9.]+) \[PROC\] Sentinel's Mark:", log, re.M)
        if len(grants) != sum(
            x["count"] for x in p["procs"] if x["name"] == "Sentinel's Mark"
        ):
            raise ValueError("Invalid mark sequence")
        for t in grants:
            events.append((int(Decimal(t) * 1000), "e1"))
    if build in FINISH:
        for t, stacks in re.findall(
            r"^([0-9.]+) Player 'Marks' gains Buff 'bullseye' \(204090\) \(stacks=(\d+)\)",
            log,
            re.M,
        ):
            events.append((int(Decimal(t) * 1000), "b" + stacks))
        # Replay delayed deposits separately from the native stochastic proc check.
        for t, value in re.findall(
            r"^([0-9.]+) Marks master_marksman residual_action delay_event_execute target=Fluffy_Pillow amount=([0-9.]+)",
            log,
            re.M,
        ):
            events.append((int(Decimal(t) * 1000), "d" + value))
        for t, value in residual:
            events.append((int(Decimal(t) * 1000), "r" + value))
    for t, spell, amount, _ in hits:
        if spell == "288613" and float(amount) == 0:
            events.append((int(Decimal(t) * 1000), "ts"))
            continue
        if spell in ("257044", "212431", "1264949") and float(amount) == 0:
            continue
        events.append((int(Decimal(t) * 1000), spell))
    # Aimed Shot completion and instant Arcane Shot may share a timestamp.
    balances = {}
    for t, cost, focus in SPEND.findall(log):
        if (
            float(cost) not in (16, 35)
            and not (build in LOCK and float(cost) == 0)
            and not ((build in WITH_EXPLOSIVE) and float(cost) == 20)
            and not (build in EXECUTE and float(cost) in (4, 10))
            and not (build in TENSILE and float(cost) == 14)
        ):
            raise ValueError(cost)
        balances[int(Decimal(t) * 1000)] = focus
    events.extend((t, "f" + f) for t, f in balances.items())
    outcomes = []
    if build in LOCK:
        procs = {
            int(Decimal(t) * 1000)
            for t in re.findall(
                r"^([0-9.]+) Player 'Marks' gains Buff 'lock_and_load'", log, re.M
            )
        }
        autos = [t for t, spell in events if spell == "75"]
        if build in QUIVER:
            channels = re.findall(
                r"^([0-9.]+) Player 'Marks' performs Action 'rapid_fire' \(257044\)",
                log,
                re.M,
            )
            wind = set(re.findall(r"^([0-9.]+) \[PROC\] Windrunner Quiver:", log, re.M))
            count = sum(
                x["count"]
                for x in p.get("procs", [])
                if x["name"] == "Windrunner Quiver"
            )
            if len(wind) != count or not wind.issubset(channels):
                raise ValueError("Invalid Quiver sequence")
            times = {int(Decimal(t) * 1000) for t in wind}
            if times.intersection(autos):
                raise ValueError("Ambiguous auto and channel proc")
            procs -= times
        if build in CHAKRAM:
            casts = {
                int(Decimal(t) * 1000)
                for t in re.findall(
                    r"^([0-9.]+) Player 'Marks' performs Action 'moonlight_chakram' \(1264949\)",
                    log,
                    re.M,
                )
            }
            if casts.intersection(autos) or not casts.issubset(procs):
                raise ValueError("Ambiguous Stalk and Strike")
            procs -= casts
        if not procs.issubset(autos):
            raise ValueError("Proc without auto impact")
        outcomes = ["".join("1" if t in procs else "0" for t in autos)]
    if build in ("surging", "resets", *FIRE, *QUIVER, *AIM, *WITH_EXPLOSIVE):
        releases = re.findall(
            r"^([0-9.]+) Player 'Marks' performs Action 'aimed_shot' \(19434\)",
            log,
            re.M,
        )
        name = "Surging Shots Rapid Fire reset"
        resets = set(re.findall(r"^([0-9.]+) \[PROC\] " + name + ":", log, re.M))
        count = sum(x["count"] for x in p.get("procs", []) if x["name"] == name)
        if len(resets) != count or not resets.issubset(releases):
            raise ValueError("Invalid Rapid Fire reset sequence")
        outcomes.append("s" + "".join("1" if t in resets else "0" for t in releases))
    if build in QUIVER:
        outcomes.append("q" + "".join("1" if t in wind else "0" for t in channels))
    if build in FIRE or build == "quiver_fire":
        normal, boosted = (
            ("2.270565", "2.724678")
            if build == "quiver_fire"
            else ("2.06415", "2.47698")
        )
        # Fixed bow and no other dynamic direct damage multipliers in these controls.
        multipliers = re.findall(
            r"^.*direct amount for Action 'rapid_fire_tick' \(257045\): .*? mult=([0-9.]+) ",
            log,
            re.M,
        )
        ticks = sum(spell == "257045" for _, spell in events)
        if (
            not ticks
            or len(multipliers) < ticks
            or not set(multipliers) <= {normal, boosted}
        ):
            raise ValueError("Unexpected Rapid Fire damage multiplier")
        # Missiles that have not arrived by the encounter end do not score.
        outcomes.append(
            "m" + "".join("1" if v == boosted else "0" for v in multipliers[:ticks])
        )
    print(
        BUILDS[build],
        haste,
        yards,
        seconds,
        *outcomes,
        *(f"{t}/{code}" for t, code in sorted(events)),
    )


if __name__ == "__main__":
    for build in controls(sys.argv)[0]:
        cases = [(1050, 40, 120), (145, 5, 45), (845, 28, 90), (1870, 35, 180)]
        if build in ("calling", "resets", *FIRE, *QUIVER, *AIM, *WITH_EXPLOSIVE):
            cases.extend([(1050, 40, 300), (700, 25, 300)])
        for case in cases:
            trace(sys.argv[1], build, *case)
