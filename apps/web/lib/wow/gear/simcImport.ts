import {foreverSlots,type Edition,type GearSlot} from "./slots";

// simulationcraft/simc-addon core.lua GetSimcProfile. Bag, character bank
// and warband bank share a section. Weekly choices are never owned copies.
const slots:Record<string,GearSlot> = Object.fromEntries(foreverSlots.map(s=>[s.toLowerCase().replace(/_(\d)$/,"$1"),s]));
const integer=(s:string)=>/^\d{1,8}$/.test(s)?Number(s):NaN;
const list=(s:string)=>s.split("/").map(integer);
export type ExportItem={slot:GearSlot;id:number;bonusIds:number[];enchantId?:number;gemIds?:number[];dropLevel?:number};
export type InventoryExport={importedAt?:number;edition:Edition;name:string;server:string;region:string;level:number;build:string;
  equipped:Partial<Record<GearSlot,number>>;bags:ExportItem[];vault:ExportItem[];skipped:number;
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
  for (const line of text.split("\n")) {
    if(line.startsWith("###")) {
      area=line==="### Gear from Bags"?"bags":line==="### Weekly Reward Choices"?"vault":"other";
      if(area!=="other"&&sections.has(area))throw new Error("repeated_section");
      sections.add(area);
      continue;
    }
    if(line.startsWith("# slot_high_watermarks=")) {
      for (const part of line.split("=")[1].split("/").filter(Boolean)) {
        const [slot,character,account,...rest]=part.split(":").map(integer);
        if(rest.length||![slot,character,account].every(Number.isInteger)||slot>16||character>1000||account>1000||data.marks[slot])
          throw new Error("invalid_watermark");
        data.marks[slot]={character,account};
      }
    }
    if(line.startsWith("# upgrade_currencies=")||line.startsWith("# catalyst_currencies=")) {
      for(const token of line.split("=")[1].split("/")) {
        const m=(line.startsWith("# catalyst_currencies=")?"c:"+token:token).match(/^c:(\d{1,8}):(\d{1,8})$/);
        if(m)data.currencies[Number(m[1])]=Number(m[2]);
      }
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
      data.equipped[slot]=id;continue;
    }
    const row:ExportItem={id,slot,bonusIds:[]};
    const keys=new Set<string>();
    let safe=true;
    for(const field of match[4].split(",").slice(1)) {
      const [k,v,...rest]=field.split("=");
      const ids=list(v??"");
      if(keys.has(k)||rest.length||!ids.every(Number.isSafeInteger)||ids.length>48){safe=false;break;}
      keys.add(k);
      if(k==="bonus_id"&&ids.every(Boolean))row.bonusIds=ids;
      else if(k==="drop_level"&&ids.length===1&&ids[0]>0&&ids[0]<=level)row.dropLevel=ids[0];
      else if(k==="enchant_id"&&ids.length===1&&ids[0])row.enchantId=ids[0];
      else if(k==="gem_id"&&ids.length<=3)row.gemIds=ids;
      else safe=false;
    }
    if(!safe)data.skipped++;else data[area].push(row);
  }
  if(!Object.keys(data.equipped).length || data.bags.length+data.vault.length>512)throw new Error("invalid_export");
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
