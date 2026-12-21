"""Measure isolated stat contributions. This diagnostic never approves a swap."""
import argparse
from copy import copy,deepcopy
import json
from pathlib import Path
from statistics import mean

from auctions import EquipLimits,with_gear
from calibrate import digest,Scorer,SLOTS
from native_hands import translate,with_damage
from native_loot import catalog_data,engine_id,passive_row,validate_set_change
from native_mobs import targeted
from native_sets import isolated
from variants import MarketCatalog
from verify_dev_gear import require
from verify_native_drops import controls,neutral_data
from verify_native_hands import check_state
from verify_passive_ranged import without_damage


def project(catalog,i,engine,spec,slot,gear):
    item=deepcopy(catalog.items[i])
    isolated(catalog,i,gear.values())
    for k in ('itemEffects','procRate','areaTypes','mobTypes','creatureFamilies'):
        item.pop(k,None)
    scale=item['scalingOptions']['0']
    scale.pop('mobTypeStats',None)
    plain=copy(catalog)
    plain.items=catalog.items|{i:item}
    ident=engine_id(engine,i)
    if i==5198:
        require(item['rangedWeaponType']==5 and not scale.get('stats'),'Changed wand')
        return with_damage(dict(id=ident,name=item['name'],equipSlots=['ranged'],slot='Ranged',stats={},
                                spellSchool=item['spellSchool'],subclass='Wand',effects=[]),item)
    if item['type']>=13:
        return translate(plain,i,engine,ident)
    if item['type']==12 and not scale.get('stats'):
        return dict(id=ident,name=item['name'],equipSlots=['trinket1','trinket2'],slot='Trinket',stats={},effects=[])
    return passive_row(plain,i,engine,gear.values(),spec=spec,slot=slot)


def sample(catalog,profiles,ref,bundle,probe,*,actions=False):
    i,spec,slot=ref['id'],ref['spec'],ref['slot']
    engine,base,original,player=profiles[spec]
    item=catalog.items[i]
    require(digest(item)==ref['item'] and ref['index'] in player.eligible_slots(item),'Changed item')
    if slot not in ('main_hand','ranged'):
        original=original|{slot:0}
    gear=validate_set_change(catalog,original,{slot:i})
    require(EquipLimits(catalog.items).valid(gear),'Invalid control')
    profile=base|dict(iterations=750,duration=120,seed=3241701)
    if item.get('mobTypes'):
        profile=targeted(profile,engine,3)
    row=project(catalog,i,engine,spec,slot,gear)
    equipped=gear|{slot:row['id']}
    trial=with_gear(engine,profile,equipped)
    with (catalog_data(bundle,engine,{i},[row]) as data,neutral_data(data,{row['id']}) as blank,
          Scorer(bundle,data) as direct,Scorer(probe,data) as counted,Scorer(bundle,blank) as neutral):
        actual=direct.score(engine,trial)
        observed=counted.score(engine,trial)
        starts,attempts=observed.pop('starts'),observed.pop('attempts')
        extra = {}
        if actions:
            extra["actions"] = observed.pop("actions")
            require(extra["actions"] and all(not any(row) for name in ("timed","caster")
                                             for row in observed.pop(name)), "Unexpected item counters")
        force=observed.pop('force',None)
        require(not force or all(not pair[1] for pair in force),'Unexpected glove trigger')
        if item['type']>=13:
            check_state(engine,equipped,slot,row,item,actual,observed)
        else:
            state=observed.pop('placement')
            require(state==equipped if engine=='paladin' else state['ids']==[x for x in equipped.values() if x],
                    'Different slot')
        bonus=dict(slot=slot if engine=='paladin' else SLOTS[slot],changes=row['stats']) if row['stats'] else None
        restored=neutral.score(engine,trial,bonus)
        require(starts==len(actual['scores'])==750 and min(actual['scores'])>0 and actual==observed==restored,
                'Different native projection')
    weak=None
    if slot in ('main_hand','ranged') and 'weaponDamageMax' in row:
        alternate=without_damage(row) if slot=='ranged' else row|dict(weaponDamageMin=1,weaponDamageMax=1)
        with catalog_data(bundle,engine,{i},[alternate]) as changed,Scorer(bundle,changed) as meter:
            weak=digest(meter.score(engine,trial))
    return dict(spec=spec,id=i,slot=slot,item=ref['item'],row=digest(row),trial=digest(trial),after=digest(actual),
                restored=digest(restored),observed=digest(observed),weak=weak,starts=starts,attempts=attempts,
                dps=mean(actual['scores']),**extra)


def measure(database,bundle,probe,reference,output):
    output.mkdir(exist_ok=True,parents=True)
    require(not any(output.glob("*.json")),"Use an empty output folder")
    failed=[]
    catalog=MarketCatalog.load(database)
    profiles=dict(controls(bundle,catalog))
    require(any(reference.glob("*.json")),"Empty reference set")
    for f in sorted(reference.glob('*.json')):
        target=output/f.name
        try:
            row=sample(catalog,profiles,json.loads(f.read_bytes()),bundle,probe)
            target.write_text(json.dumps(row,indent=2)+'\n')
            print(row['id'],row['attempts'],row['weak']==row['after'],flush=True)
        except Exception as exc:
            failed.append(f.stem)
            print('ERROR',f.stem,str(exc)[:155],flush=True)
    require(not failed,f"Failed measurements: {failed}")


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ('database','bundle','reference','probe','output'):
        parser.add_argument('--'+key,type=Path,required=True)
    measure(**vars(parser.parse_args()))
