"""Identify direct talent effect reads. Infer units only, never proc conditions."""

import re
from collections import defaultdict
from pathlib import Path

READ = re.compile(
    r"\btalents?\.(?:\w+\.)*(\w+)->effectN\(\s*(\d+)\s*\)\.(percent|time_value|base_value)\(\s*\)"
)


def token(s):
    return re.sub("[^a-z0-9]", "", s.lower())


def annotate(dbc, specs, rows, spells):
    index = defaultdict(set)
    for t in rows:
        if t["spell"] and t["tree"] != 6:
            cls = specs[t["specs"][0]][0]
            index[cls, token(t["name"])].add(t["spell"])
    modules = dbc.parents[1] / "class_modules"
    reads = defaultdict(lambda: defaultdict(set))
    for path in sorted(modules.rglob("*.cpp")):
        if "apl" in path.parts:
            continue
        owners = {
            cls
            for cls, name in specs.values()
            if name.lower().startswith(path.stem.removeprefix("sc_") + "_")
            or name.lower().startswith(path.parent.name + "_")
        }
        if len(owners) != 1:
            continue
        cls = owners.pop()
        code = re.sub(
            r"/\*.*?\*/|//[^\n]*",
            lambda m: "\n" * m[0].count("\n"),
            path.read_text(),
            flags=re.S,
        )
        # A specialization-qualified member can name a separate aura,
        # e.g. spell.whirlwind_buff rather than the cast in the spellbook.
        members = defaultdict(set)
        for name, sid, spec in re.findall(
            r"\bspell\.(\w+)\s*=\s*find_spell\(\s*(\d+)\s*,\s*(\w+)\s*\)", code
        ):
            if (cls, spec) in specs.values():
                members[name].add(int(sid))
        for match in re.finditer(
            r"\bspell\.(\w+)->effectN\(\s*(\d+)\s*\)\.(percent|time_value|base_value)\(\s*\)",
            code,
        ):
            name, idx, unit = match.groups()
            ids = members.get(name, set())
            if len(ids) == 1:
                line = code.count("\n", 0, match.start()) + 1
                reads[next(iter(ids)), int(idx)][unit].add(
                    f"{path.relative_to(modules)}:{line}"
                )
        for match in READ.finditer(code):
            name, idx, unit = match.groups()
            ids = index[cls, token(name)]
            if len(ids) != 1:
                continue
            sid = next(iter(ids))
            line = code.count("\n", 0, match.start()) + 1
            reads[sid, int(idx)][unit].add(f"{path.relative_to(modules)}:{line}")
    for sid, s in spells.items():
        for e in s["effects"]:
            sources = reads.get((sid, e["index"]), {})
            if (
                len(sources) != 1
                or e["value"] != e["base"]
                or not (e["type"] == 3 or e["aura"] == 4)
            ):
                continue
            unit, locations = next(iter(sources.items()))
            if unit == "base_value":
                continue
            e["read"] = unit
            e["locations"] = sorted(locations)
