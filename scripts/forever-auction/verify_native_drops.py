"""Check the passive component of every verified Forever drop on native class presets."""
import argparse
from collections import Counter, defaultdict
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from auctions import EquipLimits, equipment, with_gear
from calibrate import Scorer, SLOTS, digest, preset
from inventory import FOREVERSIMS
from loot_catalog import VERIFIED
from loot_sources import locations
from market_jobs import demos
from native_loot import NATIVE_SLOTS, combat_data, engine_id, passive_row
from native_sets import isolated
from player_gear import PlayerGear
from variants import CATALOG_SHA256, MarketCatalog


@contextmanager
def neutral_data(data, ids):
    # The second process reads identical IDs and slot restrictions, but gets
    # these permanent stats only via the native pre-conversion probe.
    with TemporaryDirectory() as working:
        folder = Path(working)
        for file in data.glob("*.json"):
            if file.name != "items.json":
                (folder/file.name).symlink_to(file.resolve())
        document = json.loads((data/"items.json").read_bytes())
        for item in document["items"]:
            if item["id"] in ids:
                item["stats"] = {}
        (folder/"items.json").write_text(json.dumps(document, separators=(",",":")))
        yield folder


def controls(bundle, catalog):
    for spec, request in sorted(demos().items()):
        engine, profile = preset(bundle/"data",spec)
        original = equipment(engine,profile)
        # Native presets have their own race, gear and rotation. Class
        # eligibility is shared, but faction cannot be taken from WoWSims.
        if profile["race"] not in ("Dwarf","Human","Night Elf"):
            raise ValueError("Review native preset faction")
        yield spec,(engine,profile,original,PlayerGear(request,catalog))


    # Eric is friendly to Alliance players. Use an explicit Horde control
    # without any Alliance-only gear, including both equipped weapons.
    engine, profile = preset(bundle/"data","warrior-fury")
    original = equipment(engine,profile) | dict(main_hand=16345,off_hand=18840,shoulders=0,back=0,waist=0,feet=0)
    profile["race"] = "Orc"
    request = demos()["warrior-fury"]
    request["raid"]["parties"][0]["players"][0]["race"] = "RaceOrc"
    yield "warrior-fury-orc-control",(engine,profile,original,PlayerGear(request,catalog))


def domain(catalog, presets):
    sources = defaultdict(list)
    for slug,zone in locations().items():
        for drop in zone["drops"]:
            sources[drop["id"]].append((slug,drop))
    assigned = defaultdict(list)
    excluded = {}
    counts = Counter()
    limits = EquipLimits(catalog.items)
    for ident, routes in sorted(sources.items()):
        try:
            passive_row(catalog,ident,"spec",[ident])
        except ValueError as exc:
            excluded[ident] = str(exc)
            continue
        usable = [(slug,d["npcId"]) for slug,d in routes if "alliance" not in d.get("friendly",[])]
        horde = not usable
        if horde:
            usable = [(slug,d["npcId"]) for slug,d in routes if "horde" not in d.get("friendly",[])]
        if not usable:
            raise ValueError(f"No faction can obtain {ident}")
        choices = []
        for spec,(engine,_,original,player) in presets.items():
            if spec.endswith("-orc-control")!=horde or ident in original.values():
                continue
            for index in player.eligible_slots(catalog.items[ident]):
                key = NATIVE_SLOTS[index]
                if not limits.valid(original | {key:ident}):
                    continue
                try:
                    isolated(catalog,ident,(original|{key:ident}).values())
                except ValueError:
                    continue
                choices.append((len(assigned[spec]),counts[key],spec,key))
        if not choices:
            excluded[ident] = "No compatible native preset"
            continue
        _,_,spec,key = min(choices)
        assigned[spec].append((ident,key,usable))
        counts[key] += 1
    return assigned,excluded


def verify(bundle,database,report):
    catalog = MarketCatalog.load(database)
    presets = dict(controls(bundle,catalog))
    assigned,excluded = domain(catalog,presets)
    rows = []
    for spec,group in sorted(assigned.items()):
        engine,profile,original,_ = presets[spec]
        ids = {ident for ident,_,_ in group}
        if ids.intersection(original.values()):
            raise ValueError("Candidate changes an unselected slot")
        # Both processes wear the same item. No before/after bonus delta is inferred.
        loadouts = {ident:list((original|{slot:ident}).values())
                    for ident,slot,_ in group}
        with combat_data(bundle,engine,catalog,ids,loadouts) as data, neutral_data(data,{engine_id(engine,i) for i in ids}) as neutral, \
                Scorer(bundle,data) as direct, Scorer(bundle,neutral) as probe:
            for i,(ident,slot,routes) in enumerate(group):
                # Full-size seed control on each class. Short runs for exact
                # sample equality only, never for estimating a DPS gain.
                profile.update(iterations=750 if i==0 else 64,seed=3241701,duration=120)
                equipped = with_gear(engine,profile,original | {slot:engine_id(engine,ident)})
                vector = passive_row(catalog,ident,engine,loadouts[ident])["stats"]
                actual = direct.score(engine,equipped)
                replay = probe.score(engine,equipped,dict(
                    slot=slot if engine=="paladin" else SLOTS[slot],changes=vector))
                if actual!=replay or not all(n>0 for n in actual["scores"]):
                    raise ValueError(f"{spec} {slot} {ident}: native item/probe mismatch")
                evidence = {}
                if catalog.items[ident].get("setId"):
                    evidence = dict(isolatedSet=catalog.items[ident]["setId"],equipment=original|{slot:ident})
                rows.append(dict(**evidence,id=ident,slot=slot,spec=spec,race=profile["race"],routes=routes,stats=vector,
                                 iterations=profile["iterations"],direct=digest(actual),probe=digest(replay)))
        print(spec,len(group),flush=True)
    result = dict(revision=FOREVERSIMS,catalog=CATALOG_SHA256,
                  loot=hashlib.sha256(VERIFIED.read_bytes()).hexdigest(),seed=3241701,seconds=120,
                  scope="Native preset item and stat-probe parity only. No ranking or personal DPS.",
                  rows=rows,excluded=excluded)
    report.write_text(json.dumps(result,indent=2)+"\n")
    print(len(rows),"checked",len(excluded),"excluded",flush=True)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","report"):
        parser.add_argument("--"+name,type=Path,required=True)
    verify(**vars(parser.parse_args()))
