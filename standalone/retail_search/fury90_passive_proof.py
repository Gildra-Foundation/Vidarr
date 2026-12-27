"""M95 validation only. Remove twelve DBC spell links in a private M70 build."""

import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
import re
import shlex
import shutil
import subprocess

from .fury_build import Native
from .fury90_inputs import markets, placements
from .fury90_native import args
from .fury90_screen import changes, execute, profile, result
from .market_effects import digest

LINKS = "d263146e93c6e05dc158a6fd91f272ecbe070e835d8dbfc73ff75e48552390c9"
LEGACY = (
    123891,
    123892,
    123893,
    123896,
    123897,
    123898,
    127016,
    127017,
    127031,
    127032,
    128978,
)
EXPECTED = {i: [226221, 5, 0, -1, -1] for i in LEGACY} | {
    245751: [336126, 0, 0, -1, -1]
}
N = 20
SEED = 301901


def disabled(text):
    seen = []

    def replace(match):
        ident = int(match[3])
        if ident not in EXPECTED:
            return match[0]
        spell, trigger, *_ = EXPECTED[ident]
        if (int(match[2]), int(match[4])) != (spell, trigger):
            raise ValueError("unexpected link")
        seen.append(ident)
        return match[1] + "     0" + match[0][len(match[1]) + len(match[2]) :]

    result = re.sub(
        r"(?m)^(  \{ +\d+, )(\d{6}), (\d+), +0, +(\d+), +0, +-1, +-1 \},", replace, text
    )
    if sorted(seen) != sorted(EXPECTED):
        raise ValueError("wrong DBC link count")
    return result


def build(root, out):
    """Reuse the pinned objects, with no writes to the original SimC tree."""
    binary = Native.ENCHANTS.executable(root)
    Native.ENCHANTS.verify(binary)
    engine = binary.parent
    source = engine / "dbc/item_effect.cpp"
    links = engine / "dbc/generated/item_effect.inc"
    if digest(links) != LINKS:
        raise ValueError("different DBC")
    commands = subprocess.check_output(
        ["make", "-n", "-W", "dbc/item_effect.cpp", "release", "SC_NO_NETWORKING=1"],
        cwd=engine,
        text=True,
    ).splitlines()
    (compile_cmd,) = [
        shlex.split(c)
        for c in commands
        if " -c dbc/item_effect.cpp -o dbc/item_effect.o" in c
    ]
    (link_cmd,) = [
        shlex.split(c)
        for c in commands
        if c.startswith("c++ ") and " -o simc " in c and "dbc/item_effect.o" in c
    ]
    out.mkdir(parents=True, exist_ok=False)
    (out / "generated").mkdir()
    shutil.copyfile(source, out / source.name)
    obj = out / "item_effect.o"
    data = links.read_text()
    for name, contents in [("control", data), ("disabled", disabled(data))]:
        (out / "generated" / links.name).write_text(contents)
        compile_cmd[-3:] = [out / source.name, "-o", obj]
        subprocess.run([*compile_cmd, "-Idbc"], cwd=engine, check=True)
        link = list(link_cmd)
        link[link.index("dbc/item_effect.o")] = obj
        link[link.index("-o") + 1] = out / name
        subprocess.run(link, cwd=engine, check=True)
        if name == "control":
            Native.ENCHANTS.verify(out / name)
    if (
        digest(out / "disabled")
        != "ad7ca6953ae2f87e507e3f78ab1d543d41e52b4e0c0984cd177ece82b48a2870"
    ):
        raise ValueError("unexpected disabled build")
    return binary, out / "disabled"


def variants(market):
    jobs = {}
    for region in markets(market):
        for row in region["candidates"]:
            ident = row["equip"]["itemId"]
            if ident in EXPECTED:
                for _, command in placements(row):
                    value = ident, row["level"]
                    if jobs.setdefault(command, value) != value:
                        raise ValueError("ambiguous variant")
    if len(jobs) != 76:
        raise ValueError("missing exact slot or variant")
    return jobs


def normalize(actor, slot, ident, off):
    item = actor["gear"][slot]
    if (
        item["id"] != ident
        or item.pop("gildra_no_item_effects") is not off
        or item.pop("gildra_item_spells_v1", None) != (None if off else EXPECTED[ident])
        or item.pop("gildra_item_handlers_v1", None) != (None if off else [])
        or len(item["gildra_applied_stats_v1"]) != 46
    ):
        raise ValueError("unexpected handler or DBC intervention")
    # Scaling inputs are diagnostic annotations conditioned on the spell list.
    item.pop("gildra_scaling_inputs_v1", None)
    collected = actor["collected_data"]
    return (
        actor["gear"],
        actor["stats"],
        actor["buffs"],
        collected["buffed_stats"],
        collected["action_sequence"],
        collected["dps"],
    )


def prove(pair, market, out):
    lines, equipped, consumes = profile()
    talents = next(
        line.split("=", 1)[1] for line in lines if line.startswith("talents=")
    )
    settings = dict(
        iterations=N + 1,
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

    def fight(binary, request, retained):
        text = [request.get(x.split("=", 1)[0], x) for x in lines]
        with execute(binary, out, text + args(N, SEED), False) as path:
            report = json.loads((path / "report.json").read_bytes())
        summary = result(report, settings, talents, consumes, request, retained, SEED)
        return report["sim"]["players"][0], summary

    original = fight(pair[0], equipped, None)[0]["gear"]
    tmp = out / "proof.tmp"
    with tmp.open("w") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(
            (
                "command",
                "item",
                "level",
                "spell",
                "n",
                "seed",
                "enabled_dps",
                "disabled_dps",
                "matched_sha256",
            )
        )
        jobs = sorted(variants(market).items())
        for command, (ident, level) in jobs:
            request = changes((command,), equipped)
            (slot,) = request
            payloads = []
            for off, binary in zip((False, True), pair, strict=True):
                actor, summary = fight(binary, request, original)
                if summary["levels"] != [level]:
                    raise ValueError("different resolved level")
                payloads.append(normalize(actor, slot, ident, off))
            left, right = payloads
            if left != right:
                raise ValueError(
                    f"{command} differs at {[i for i in range(len(left)) if left[i]!=right[i]]}"
                )
            key = sha256(json.dumps(left, sort_keys=True).encode()).hexdigest()
            writer.writerow(
                (
                    command,
                    ident,
                    level,
                    EXPECTED[ident][0],
                    N,
                    SEED,
                    left[-1]["mean"],
                    right[-1]["mean"],
                    key,
                )
            )
            f.flush()
    tmp.rename(out / "proof.csv")
    return sha256(
        json.dumps([(cmd, i, v) for cmd, (i, v) in jobs]).encode()
    ).hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("market", type=Path)
    parser.add_argument("out", type=Path)
    options = parser.parse_args()
    binaries = build(options.root.resolve(), options.out.resolve())
    print(digest(binaries[1]), flush=True)
    print(prove(binaries, options.market, options.out))
    print(digest(options.out / "proof.csv"))
