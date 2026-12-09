"""Reconcile Book of the Dead with the WoWSims guardian and the same rotations without it."""
import argparse
import json
from math import isclose
import os
from pathlib import Path
from statistics import mean

from auctions import with_gear
from calibrate import digest, Scorer
from native_loot import catalog_data, validate_set_change
from variants import MarketCatalog
from verify_dev_gear import require
from verify_effect_components import project
from verify_native_drops import controls
from verify_native_hands import check_state
from verify_opportunities import score
from verify_utility import primary

BOOK = 13353
MARKER = "Use: Summon Skeleton (17490)"
SAMPLES = 750
SECONDS = 120
SWINGS = 31 * SAMPLES


def reference_events(events, active):
    use, = events["actions"]
    require(use["id"]["RawId"] == {"ItemId":BOOK} and
            sum(t.get("casts",0) for t in use["targets"]) == (SAMPLES if active else 0),
            "Wrong summon count")
    swings = [(a,t) for a in events["skeleton"] for t in a["targets"] if t.get("casts") or t.get("damage")]
    if not active:
        require(not swings and events["skeletonDps"] == 0, "Unexpected guardian")
        return 0
    (attack,t), = swings
    require(attack["id"] == {"RawId":{"OtherId":3},"tag":14} and attack["is_melee"]
            and not t.get("unit_index") and t["casts"] == SWINGS
            and t["hits"] + t["glances"] + t["dodges"] + t["misses"] == SWINGS
            and not t.get("crits") and t["damage"] > 0
            and isclose(t["damage"]/(SAMPLES*SECONDS),events["skeletonDps"]), "Invalid melee table")
    return t["hits"] + t["glances"]


def check_actions(actions, previous, events, delta, active):
    reference_hits = reference_events(events,active)
    owner = dict(actions)
    if active:
        require(owner.pop("Summon Skeleton")==[SAMPLES,0,0], "Wrong native summon count")
        casts,hits,damage = owner.pop("Summoned Skeleton - Melee")
        # Independent streams. At 23,250 swings, four pooled binomial SE
        # for the difference in hit counts are about 304 swings.
        tolerance = 4 * (2 * SWINGS * 0.855 * 0.145)**0.5
        require(casts==SWINGS and abs(hits-reference_hits)<=tolerance and
                isclose(damage/(SAMPLES*SECONDS),delta) and
                isclose(events["skeletonDps"],delta,rel_tol=0.02), "Different guardian contribution")
    else:
        require(delta==0, "Idle skeleton dealt damage")
    require(owner==previous, "Owner rotation changed")


def verify(database,bundle,probe,reference,evidence,output):
    os.environ["FOREVER_COUNT_ACTIONS"]="1"
    catalog = MarketCatalog.load(database)
    profiles = dict(controls(bundle,catalog))
    output.mkdir(exist_ok=True,parents=True)
    for spec in ("rogue-combat","warrior-fury"):
        active = spec == "rogue-combat"
        engine,base,original,player = profiles[spec]
        prev = json.loads((evidence/f"{spec}-13353.json").read_bytes())
        n = prev["native"]
        slot = "off_hand"
        gear = validate_set_change(catalog,original|{slot:0},{slot:BOOK})
        trial = with_gear(engine,base|dict(iterations=SAMPLES,duration=SECONDS,seed=3241701),gear)
        row = project(catalog,BOOK,engine,spec,slot,gear)
        q = primary(player,15,BOOK)
        q["simOptions"]["iterations"]=SAMPLES
        require(prev["request"]==digest(q) and prev["item"]==digest(catalog.items[BOOK])
                and digest(trial)==n["trial"] and digest(row)==n["row"],"Changed profile")
        result,events = score(reference/"score-pair-batch",q)
        require(result==prev["measured"]["actual"],"Changed reference scores")
        with catalog_data(bundle,engine,{BOOK},[row]) as data, Scorer(bundle,data) as direct:
            blank = direct.score(engine,trial)
            require(digest(blank)==n["after"], "Changed stat-only score")
        row["effects"]=[MARKER]
        with catalog_data(bundle,engine,{BOOK},[row]) as data, Scorer(bundle,data) as direct, Scorer(probe,data) as meter:
            actual = direct.score(engine,trial)
            measured = meter.score(engine,trial)
            actions = measured.pop("actions")
            require(measured.pop("starts")==SAMPLES and measured.pop("attempts")==n["attempts"]
                    and all(not any(r) for k in ("timed","caster") for r in measured.pop(k))
                    and actual["stats"]==blank["stats"] and actual["unresolved"]==blank["unresolved"]
                    and len(actual["scores"])==SAMPLES, "Wrong native counters")
            check_state(engine,gear,slot,row,catalog.items[BOOK],actual,measured)
        delta = mean(actual["scores"])-mean(blank["scores"])
        check_actions(actions,n["actions"],events,delta,active)
        data = dict(spec=spec,slot=slot,item=prev["item"],trial=digest(trial),row=digest(row),after=digest(actual),
                    rotation=digest(player.player["rotation"]),events=events,actions=actions,delta=delta,
                    samples=SAMPLES,request=prev["request"],primary=result,baseline=n["after"])
        (output/f"{spec}.json").write_text(json.dumps(data,indent=2)+"\n")
        print(spec,events["skeletonDps"],delta,flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ("database","bundle","probe","reference","evidence","output"):
        parser.add_argument("--"+key,type=Path,required=True)
    verify(**vars(parser.parse_args()))
