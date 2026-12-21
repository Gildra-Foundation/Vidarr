"""Explicit Forever encounter presets. Keep the imported encounter untouched by default."""
from copy import deepcopy

DEFAULTS = {"single-target":(120,1), "aoe":(60,5), "execute":(90,1)}


def parse(value):
    if not isinstance(value,dict) or set(value)-{"scenario","targets","fightLengthSeconds"}:
        raise ValueError("Invalid encounter")
    name = value.get("scenario")
    if not isinstance(name,str) or name not in DEFAULTS:
        raise ValueError("Unknown encounter")
    seconds,targets = DEFAULTS[name]
    seconds = value.get("fightLengthSeconds",seconds)
    targets = value.get("targets",targets)
    if (type(seconds) is not int or not 30<=seconds<=300 or type(targets) is not int
            or not 1<=targets<=8 or (name!="aoe" and targets!=1)):
        raise ValueError("Choose 30–300 seconds and 1–8 targets for AoE or one target otherwise")
    return dict(scenario=name,fightLengthSeconds=seconds,targets=targets)


def settings(body):
    primary = parse(body["encounter"]) if body.get("encounter") is not None else None
    comparisons = body.get("compareScenarios",[])
    if not isinstance(comparisons,list) or len(comparisons)>3:
        raise ValueError("Choose up to three comparisons")
    comparisons = [parse(x) for x in comparisons]
    for i,c in enumerate(comparisons):
        if c==primary or c in comparisons[:i]:
            raise ValueError("Choose different encounter settings")
    return primary, comparisons


def apply(source,preset):
    if not preset:
        return deepcopy(source)
    execute = preset["scenario"]=="execute"
    return dict(duration=preset["fightLengthSeconds"],durationVariation=0,
                targets=[deepcopy(source["targets"][0]) for _ in range(preset["targets"])],
                executeProportion20=1 if execute else .2,executeProportion35=1 if execute else .35)
