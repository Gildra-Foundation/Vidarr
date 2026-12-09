"""Measure reference behavior of each outstanding drop and its effect-free copy."""
import argparse
from copy import deepcopy
from pathlib import Path
import json
from statistics import mean

from auctions import EquipLimits
from calibrate import digest,paired
from loot_sources import locations
from native_loot import NATIVE_SLOTS
from reference_calibrate import Reference
from variants import MarketCatalog
from verify_dev_gear import require
from verify_mainhand_events import events
from verify_native_drops import controls
from verify_utility import primary


def choose(i,catalog,profiles):
    item=catalog.items[i]
    order={14:['rogue-combat','warrior-fury','mage-fire','priest-shadow','hunter-marksmanship'],
           13:['mage-fire','druid-balance','priest-shadow','shaman-elemental','hunter-marksmanship','warlock-destruction','warrior-fury','rogue-combat','paladin-retribution']}.get(item['type'],['mage-fire','rogue-combat','shaman-elemental','warrior-fury','warlock-destruction','hunter-marksmanship'])
    if i in (273819,12243): order=['hunter-marksmanship']
    if i==9394: order=['warrior-fury-orc-control']
    if i==274159: order=['shaman-elemental','hunter-marksmanship']
    if i==273041: order=['rogue-combat']
    if i in (274609,280071): order=['hunter-marksmanship']
    if i in (22268,280032): order=['mage-fire']
    for spec in order:
        engine,profile,original,player=profiles[spec]
        slots=list(player.eligible_slots(item))
        if not slots: continue
        index=slots[0] if item['type']==13 else slots[-1]
        slot=NATIVE_SLOTS[index]
        gear=original|{slot:i}
        if not EquipLimits(catalog.items).valid(gear):continue
        try: q=primary(player,index,i)
        except (ValueError,RuntimeError,AssertionError): continue
        q['simOptions']['iterations']=750
        return spec,index,q
    raise ValueError('No matching legal profile')


def measure(database,bundle,reference,probe,output,ids):
    output.mkdir(exist_ok=True,parents=True)
    require(not any(output.glob("*.json")),"Use an empty output folder")
    failed=[]
    require(ids and len(set(ids))==len(ids),"Empty or repeated item IDs")
    catalog=MarketCatalog.load(database)
    profiles=dict(controls(bundle,catalog))
    with Reference(reference/'score') as direct, Reference(reference/'score-effect') as stripped,Reference(probe/'score-attack') as counted:
        for i in ids:
            path=output/f'{i}.json'
            try:
                spec,index,q=choose(i,catalog,profiles)
                item=catalog.items[i]
                clone=deepcopy(q)
                clone['raid']['parties'][0]['players'][0]['equipment']['items'][index]['id']+=82000000
                full=direct.score(q)
                bare=stripped.score(clone)
                require(len(full)==len(bare)==750 and min(full+bare)>0,'Bad reference scores')
                counters=events(counted,q,full)
                sources=sorted([k,d['npcId']] for k,z in locations().items() for d in z['drops'] if d['id']==i)
                require(sources,'Missing sources')
                row=dict(id=i,spec=spec,index=index,slot=NATIVE_SLOTS[index],item=digest(item),request=digest(q),sources=sources,
                         effects=[e['buffId'] for e in item['itemEffects']],samples=750,primary=digest(full),stripped=digest(bare),
                         primaryDps=mean(full),**counters,**paired(bare,full,1))
                path.write_text(json.dumps(row,indent=2)+'\n')
                print(i,spec,counters['main'],counters['ranged'],full==bare,flush=True)
            except Exception as exc:
                failed.append(i)
                print('ERROR',i,str(exc)[:155],flush=True)
    require(not failed,f"Failed measurements: {failed}")


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ('database','bundle','reference','probe','output'):
        parser.add_argument('--'+key,type=Path,required=True)
    parser.add_argument('ids',nargs='+',type=int)
    measure(**vars(parser.parse_args()))
