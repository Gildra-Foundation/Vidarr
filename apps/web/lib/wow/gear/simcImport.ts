import {supportedAuctionModifiers,type AuctionModifier} from "../gearItemModifiers";
import {foreverSlots,type Edition,type GearSlot} from "./slots";

// simulationcraft/simc-addon core.lua GetSimcProfile. Bag, character bank
// and warband bank share a section. Weekly choices are never owned copies.
const slots:Record<string,GearSlot> = Object.fromEntries(foreverSlots.map(s=>[s.toLowerCase().replace(/_(\d)$/,"$1"),s]));
const integer=(s:string)=>/^\d{1,8}$/.test(s)?Number(s):NaN;
const list=(s:string)=>s.split("/").map(integer);
export type NpcStep={rank:number;increment:number;currency:number;cost:number;discounted:boolean};
// SimC debug serializes each rank as rank:ilvl delta:currencies:items.
// An empty array records an unsupported quote. Never replace it with a free threshold.
function parsePrices(value:string):NpcStep[] {
  const steps:NpcStep[]=[];
  if(value.length>256)return [];
  for(const entry of value.split("/")){
    const m=entry.match(/^([1-6]):([1-9]\d{0,2}):c#(344[3-6])#(0|[1-9]\d{0,3})#([01]):$/);
    if(!m)return [];
    steps.push({rank:+m[1],increment:+m[2],currency:+m[3],cost:+m[4],discounted:m[5]==="1"});
  }
  return steps;
}
export type ExportItem={npc?:NpcStep[];slot:GearSlot;id:number;bonusIds:number[];enchantId?:number;gemIds?:number[];dropLevel?:number;
  contentTuning?:number;craftedStats?:number[];redirectedBaseStats?:number;craftingQuality?:number};

// Keep the addon's original crafted stat order. The pinned SimC parser reads
// crafting_quality into a dummy variable, so never synthesize an ilvl from it.
export function inventoryModifiers(row:ExportItem) {
  const values:AuctionModifier[]=[];
  if(row.dropLevel)values.push({type:9,value:row.dropLevel});
  if(row.contentTuning)values.push({type:28,value:row.contentTuning});
  row.craftedStats?.forEach((value,i)=>values.push({type:29+i,value}));
  if(row.redirectedBaseStats)values.push({type:64,value:row.redirectedBaseStats});
  return values;
}
export type InventoryExport={exportedAt?:number;importedAt?:number;edition:Edition;name:string;server:string;region:string;level:number;build:string;
  equipped:Partial<Record<GearSlot,number>>;worn?:ExportItem[];bags:ExportItem[];vault:ExportItem[];skipped:number;
  marks:Record<number,{character:number;account:number}>;currencies:Record<number,number>};
export function parseSimcExport(raw:string,edition:Edition):InventoryExport {
  if(typeof raw!=="string"||raw.length>256*1024)throw new Error("invalid_export");
  const text=raw.replace(/\r/g,"");
  const build=text.match(/^# WoW ([\d.]+), TOC \d+/m)?.[1];
  const names=[...text.matchAll(/^(?:deathknight|demonhunter|druid|evoker|hunter|mage|monk|paladin|priest|rogue|shaman|warlock|warrior)="([^"\n]{1,80})"$/gm)];
  const get=(k:string)=>text.match(new RegExp("^"+k+"=([^\\n]+)$","m"))?.[1]??"";
  const level=integer(get("level"));
  if(!build?.startsWith(edition==="retail"?"12.":"1.60.")||!level||names.length!==1||!/^# SimC Addon /m.test(text))throw new Error("invalid_export");
  const data:InventoryExport={edition,name:names[0][1],level,region:get("region"),server:get("server"),build,
    equipped:{},bags:[],vault:[],skipped:0,marks:{},currencies:{}};
  let area:"equipped"|"bags"|"vault"|"other"="equipped";
  const sections=new Set<string>();
  let pending:NpcStep[]|undefined;
  for (const line of text.split("\n")) {
    const npc=pending;
    pending=undefined;
    if(edition==="retail"&&line.startsWith("# upgrade_levels=")){
      if(npc||area==="vault"||area==="other")throw new Error("invalid_export");
      pending=parsePrices(line.slice("# upgrade_levels=".length));
      continue;
    }
    if(npc&&!line.match(area==="bags"?/^# [a-z0-9_]+=,id=/:/^[a-z0-9_]+=,id=/))throw new Error("invalid_export");
    if(line.startsWith("###")) {
      area=line==="### Gear from Bags"?"bags":line==="### Weekly Reward Choices"?"vault":"other";
      if(area!=="other"&&sections.has(area))throw new Error("repeated_section");
      sections.add(area);
      continue;
    }
    const header=line.match(/^# (slot_high_watermarks|upgrade_currencies|catalyst_currencies)=(.*)$/);
    if(header) {
      const [,kind,body]=header;
      if(sections.has(kind))throw new Error("repeated_section");
      sections.add(kind);
      if(!body)continue;
      for(const token of body.split("/")) {
        if(kind==="slot_high_watermarks"){
          const [slot,character,account,...rest]=token.split(":").map(integer);
          if(rest.length||![slot,character,account].every(Number.isInteger)||slot>16||character>1000||account>1000||data.marks[slot])
            throw new Error("invalid_watermark");
          data.marks[slot]={character,account};
          continue;
        }
        // GetUpgradeCurrencies also exports item counts in a different ID namespace.
        const catalyst=kind==="catalyst_currencies";
        const entry=(catalyst?"c:"+token:token).match(/^([ci]):(\d{1,8}):(\d{1,8})$/);
        if(!entry||!Number(entry[2]))throw new Error("invalid_currency");
        if(entry[1]==="i")continue;
        const id=Number(entry[2]);
        if(Object.hasOwn(data.currencies,id)||(catalyst?id>=3443&&id<=3446:id===3465))
          throw new Error("invalid_currency");
        data.currencies[id]=Number(entry[3]);
      }
      continue;
    }
    const match=line.match(/^(# )?([a-z0-9_]+)=,id=(\d+)(.*)$/);
    if(!match)continue;
    if(!match[1])area="equipped";
    if(area==="other"||!!match[1]===(area==="equipped"))continue;
    const slot=slots[match[2]],id=integer(match[3]);
    if(["shirt","tabard","ammo"].includes(match[2]))continue;
    if(!slot||!id||(slot==="RANGED"&&edition==="retail")){data.skipped++;continue;}
    if(area==="equipped") {
      if(data.equipped[slot])throw new Error("duplicate_slot");
      data.equipped[slot]=id;
      if(!npc)continue;
    }
    const row:ExportItem={id,slot,bonusIds:[],...(npc?{npc}:{})};
    const keys=new Set<string>();
    let safe=!match[4]||match[4].startsWith(",");
    for(const field of match[4].split(",").slice(1)) {
      const [k,v,...rest]=field.split("=");
      const ids=list(v??"");
      if(keys.has(k)||rest.length||!ids.every(Number.isSafeInteger)||ids.length>48){safe=false;break;}
      keys.add(k);
      if(k==="bonus_id"&&ids.every(Boolean))row.bonusIds=ids;
      else if(k==="drop_level"&&ids.length===1&&ids[0]>0&&ids[0]<=level)row.dropLevel=ids[0];
      else if(edition==="retail"&&k==="content_tuning"&&ids.length===1&&ids[0])row.contentTuning=ids[0];
      else if(edition==="retail"&&k==="redirected_base_stats"&&ids.length===1&&ids[0])row.redirectedBaseStats=ids[0];
      else if(edition==="retail"&&k==="crafted_stats"&&ids.length<=2&&new Set(ids).size===ids.length)row.craftedStats=ids;
      else if(edition==="retail"&&k==="crafting_quality"&&ids.length===1&&ids[0]>=1&&ids[0]<=5)row.craftingQuality=ids[0];
      else if(k==="enchant_id"&&ids.length===1&&ids[0])row.enchantId=ids[0];
      else if(k==="gem_id"&&ids.length<=3)row.gemIds=ids;
      else safe=false;
    }
    if(!safe||!supportedAuctionModifiers(inventoryModifiers(row))||
       (row.craftingQuality&&!row.bonusIds.length))data.skipped++;
    else if(area==="equipped")(data.worn??=[]).push(row);
    else data[area].push(row);
  }
  if(pending||!Object.keys(data.equipped).length || data.bags.length+data.vault.length>512)throw new Error("invalid_export");
  return data;
}

const normalize=(n:string)=>n.toLowerCase().normalize("NFC").replace(/[\s'’_-]/g,"");
export function assertInventoryProfile(data:InventoryExport,character:{name:string;level:number;region:string;realm:{slug:string;name:string}},
  gear:{itemId:number;slotType:string}[]) {
  if(data.level!==character.level||normalize(data.name)!==normalize(character.name)||normalize(data.region)!==normalize(character.region)||
     ![character.realm.slug,character.realm.name].some(n=>normalize(n)===normalize(data.server))||
     gear.filter(x=>x.itemId).length!==Object.keys(data.equipped).length||
     gear.some(x=>x.itemId&&data.equipped[x.slotType as GearSlot]!==x.itemId))throw new Error("inventory_profile_changed");
}
