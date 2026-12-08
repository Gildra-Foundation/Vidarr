import "server-only";
import {comparisonCopy} from "@/lib/wow/gear/comparisonCopy";
import {talentSpecThemes} from "@/lib/talentSpecThemes";
import {auctionVariantKey,resolvedAuctionVariant} from "../auctionItemVariant";
import {resolveAuctionVariants} from "../auctionVariantResolver";
import {currentGearSeason,lookupGearEntities} from "../gearCandidateRepository";
import {farmCandidate} from "./planner";
import {prepareFarmSet} from "./loadouts";
import {withVariant,type resolveFarmRewards} from "./rewards";
import type {FarmSimulationOption} from "./confirmation";
import {roleBuildFor,roleEngine} from "./roleEngine";
import {usesAuditedItemParser} from "../gearItemModifiers";
import {inventoryModifiers,type InventoryExport} from "../gear/simcImport";
import type {FarmActivity,FarmTarget} from "./types";
import {retailSlots} from "../gear/slots";

export async function resolveInventory(data:InventoryExport,input:Parameters<typeof resolveFarmRewards>[0]) {
  const {equipment,character,armory,signal,loadout}=input;
  const settings=input.settings!;
  const specId=armory.activeSpecializationId;
  const theme=talentSpecThemes.find(t=>t.classId===character.playableClass.id&&t.specId===specId);
  if(!theme)throw new Error("specialization_unresolved");
  const vault=!!settings.vault;
  const rows=vault?data.vault:data.bags;
  const selected:readonly string[]=settings.selectedSlots??retailSlots;
  const name=vault?(comparisonCopy[input.locale==="ru"?"ru":"en"].vault):(comparisonCopy[input.locale==="ru"?"ru":"en"].bags);
  const activity:FarmActivity={id:vault?"personal-vault":"inventory",slug:"inventory",group:"inventory",name,
    difficulty:"world",vault,access:"level_condition_met",sourceUrl:"https://github.com/simulationcraft/simc-addon",
    sourceVerifiedAt:new Date().toISOString(),lootItemsChecked:rows.length,variantsUnverified:0,targets:[]};
  const probes=rows.flatMap((row,copy)=>{
    if(settings.excludedItems?.includes(row.id))return [];
    const slots=row.slot.startsWith("FINGER_")?["FINGER_1","FINGER_2"]:row.slot.startsWith("TRINKET_")?["TRINKET_1","TRINKET_2"]:[row.slot];
    const offer={auctionId:0,buyoutCopper:0,itemId:row.id,contextId:0,quantity:1,bonusIds:row.bonusIds,
      modifiers:inventoryModifiers(row)};
    return slots.filter(slot=>selected.includes(slot)).map(slot=>({slot:slot.toLowerCase().replace(/_(\d)$/,"$1"),slotType:slot,row,copy,offer}));
  });
  const options:FarmSimulationOption[]=[];
  if(!probes.length)return {options,activity,skipped:data.skipped};
  const ids=[...new Set(probes.map(p=>p.row.id))];
  const entities=await lookupGearEntities(ids,input.locale==="ru"?"ru_RU":"en_US",signal);
  const metadata=await resolveAuctionVariants({farmBuild:roleBuildFor(theme.role),offers:probes.map(({slot,offer})=>({slot,offer})),spec:theme.slug,
    characterLevel:character.level,parallelBatches:true,batchLimit:64,signal});
  const accepted=new Set<number>();
  for(const {slotType,row,copy,offer} of probes) {
    const actual=metadata.variants.get(auctionVariantKey(offer)),entity=entities.find(e=>e.externalId===row.id);
    const current=equipment.find(e=>e.slotType===slotType);
    if(row.craftingQuality&&metadata.engine!==roleEngine&&!usesAuditedItemParser(metadata.engine))continue;
    if(!current||!actual||actual.error||actual.requiredLevel>character.level||!entity)continue;
    const candidate=farmCandidate(withVariant(entity,offer,actual),{classId:character.playableClass.id,specId,
      characterLevel:character.level,raceId:character.playableRace.id,faction:character.faction.type,
      slotType,currentItemLevel:current.itemLevel,anchorItemClassId:-1,anchorItemSubclassId:-1,
      season:{...currentGearSeason(),activityNames:[name]}},{id:copy+1,name,location:name},loadout,true);
    if(!candidate||actual.itemClassId!==candidate.itemClassId||actual.itemSubclassId!==candidate.itemSubclassId||
       actual.inventoryType!==candidate.inventoryType)continue;
    const variant=resolvedAuctionVariant(offer,actual,metadata.engine);
    candidate.itemLevel=actual.itemLevel;candidate.variants=[variant];
    candidate.constraints.uniqueEquipped||=actual.uniqueEquipped;
    candidate.constraints.setId=actual.setId||candidate.constraints.setId;
    const customization={enchantId:row.enchantId,gemIds:row.gemIds};
    const target:FarmTarget={slotType,itemId:row.id,entityId:entity.id,name:entity.name,iconUrl:entity.iconUrl,
      currentItem:current.presentation,currentItemId:current.itemId,currentItemLevel:current.itemLevel,
      quality:actual.quality,itemLevel:actual.itemLevel,stats:actual.stats,bonusIds:row.bonusIds,modifiers:offer.modifiers,
      encounterName:name,encounterId:copy+1,verification:"variant_verified",imported:customization};
    const option={activityId:activity.id,target,candidate,variantKey:variant.key,customization,copy};
    try {prepareFarmSet({settings,equipment:armory.equipment,loadout,specId},[option]);}catch{continue;}
    accepted.add(copy);
    options.push(option);activity.targets.push(target);
  }
  return {options,activity,skipped:data.skipped+new Set(probes.map(p=>p.copy)).size-accepted.size};
}
