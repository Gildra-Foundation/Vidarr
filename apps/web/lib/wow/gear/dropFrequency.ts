// NeverFF reports a rounded percentage per boss kill. Do not infer the raw
// number of drops, the player's loot share or the joint chance of two targets.
type Count={seen:number;kills:number;href:string};
type Counts=Record<string,Count>;
type PublishedRates=Record<string,{percent:number;href:string}>;
type RaidRate={seen:number;kills:number;anchor:string}|{percent:number};
type RaidRates=Record<string,RaidRate>;
export type FrequencyBook=Record<string,{source:string;samples:Record<string,number[]>;counts?:Counts;wowhead?:PublishedRates;raid?:RaidRates}>;

export function withItemCounts(book:FrequencyBook,counts:Record<string,Counts>):FrequencyBook{
  const result={...book};
  for(const [location,records] of Object.entries(counts)){
    const place=book[location];
    if(!Object.hasOwn(book,location)||place.counts||Object.keys(records).some(key=>Object.hasOwn(place.samples,key))){
      throw new Error("Unmatched or overlapping Forever item observations");
    }
    result[location]={...place,counts:records};
  }
  return result;
}

// Wowhead publishes a percentage without a kill count. Keep it separate from samples.
function published(rate:PublishedRates[string],id:number){
  return Number.isFinite(rate.percent)&&rate.percent>0&&rate.percent<=100&&
    /^https:\/\/www\.wowhead\.com\/forever\/item=(\d+)\/[a-z0-9-]+$/.exec(rate.href)?.[1]===String(id);
}

export function withWowheadRates(book:FrequencyBook,rates:Record<string,PublishedRates>):FrequencyBook{
  const result={...book};
  for(const [location,records] of Object.entries(rates)){
    const place=book[location];
    if(!Object.hasOwn(book,location)||place.wowhead||Object.entries(records).some(([key,rate])=>
      !/^[1-9]\d*\/[1-9]\d*$/.test(key)||Object.hasOwn(place.samples,key)||place.counts?.[key]||
      !published(rate,Number(key.split("/")[1])))){
      throw new Error("Invalid or overlapping Forever Wowhead rate");
    }
    result[location]={...place,wowhead:records};
  }
  return result;
}

// Wilson score interval for the observed fraction of kills with a drop.
// This describes sampling uncertainty, not group allocation or recording bias.
function measured({seen,kills,href}:Count){
  if(!Number.isSafeInteger(seen)||!Number.isSafeInteger(kills)||seen<1||seen>kills)return;
  const z=1.959963984540054,p=seen/kills,z2=z*z;
  const center=(seen+z2/2)/(kills+z2);
  const half=z*Math.sqrt(seen*(1-p)+z2/4)/(kills+z2);
  return {percent:100*p,kills,rare:false,href,seen,
    lower:Math.max(0,100*(center-half)),upper:Math.min(100,100*(center+half))};
}
export type DropSource={location:string;zone:string;boss:string;npcId:number|null;encounterId?:number;evidence:string};
type Target={slot:string;item?:{id?:number;randomSuffix?:number};sources?:DropSource[]};

const raids=new Set(["onyxias-lair","hyjal-summit","barrow-deeps"]);
export const isRaidLocation=(location:string)=>raids.has(location);
export function withRaidRates(book:FrequencyBook,rates:Record<string,RaidRates>):FrequencyBook{
  const result={...book};
  for(const [location,raid] of Object.entries(rates)){
    if(!raids.has(location)||Object.hasOwn(result,location))throw new Error("Invalid Forever raid location");
    result[location]={source:location,samples:{},raid};
  }
  return result;
}

function bossKey(src:DropSource){
  return src.npcId??("encounter-"+src.encounterId);
}

type RaidSample = (NonNullable<ReturnType<typeof measured>> & {provider:"60.tools"})
  | {percent:number;rare:false;provider:"NeverFF";href:string};

function raidFrequency(location:string,rate:RaidRate):RaidSample|undefined{
  if(!raids.has(location))return;
  if("percent" in rate){
    if(!Number.isFinite(rate.percent)||rate.percent<=0||rate.percent>100)return;
    return {percent:rate.percent,rare:false,provider:"NeverFF" as const,
      href:"https://www.neverff.com/wow-forever/raids/"+location};
  }
  if(!/^[a-z0-9-]+$/.test(rate.anchor))return;
  const slug=location==="onyxias-lair"?"onyxia-s-lair":location;
  const sample=measured({...rate,href:"https://www.60.tools/raids/"+slug+"#reported-"+rate.anchor});
  if(sample)return {...sample,provider:"60.tools" as const};
}

type Frequency = RaidSample | NonNullable<ReturnType<typeof measured>>
  | {percent:number;href:string;rare:boolean;provider:"Wowhead"}
  | {percent:number;href:string;rare:boolean;kills:number};

export function frequency(book:FrequencyBook,src:DropSource,item:Target["item"]):Frequency|undefined{
  if(!item?.id||item.randomSuffix||!Object.hasOwn(book,src.location))return;
  const place=book[src.location];
  const key=bossKey(src)+"/"+item.id;
  if(place.raid)return place.raid[key]&&raidFrequency(src.location,place.raid[key]);
  const sample=place.samples[key],counts=place.counts?.[key];
  const external=place.wowhead?.[key];
  if(external){
    if(sample||counts||!published(external,item.id))return;
    return {percent:external.percent,href:external.href,rare:false,provider:"Wowhead" as const};
  }
  if(counts)return !sample&&/^https:\/\/azeroth[.]wiki\/forever\/items\/[a-z0-9-]+$/.test(counts.href)?measured(counts):undefined;
  if(!sample||(sample.length!==3&&(sample.length!==4||sample[3]!==1))||!/^[-a-z0-9]+$/.test(place.source))return;
  const [percent,kills,section]=sample;
  if(!Number.isFinite(percent)||percent<=0||percent>100||!Number.isSafeInteger(kills)||kills<=0||
    !Number.isSafeInteger(section)||section<=0)return;
  return {percent,kills,rare:sample[3]===1,href:"https://www.neverff.com/wow-forever/dungeons/"+place.source+"#boss-"+section};
}

export function farmTimes(book:FrequencyBook,targets:Target[],minutes:Record<string,string>,done:readonly number[]){
  const attempts=new Map<string,DropSource & {rare:boolean}>();
  const estimates=targets.flatMap(target=>{
    const item=target.item;
    if(!item?.id||done.includes(item.id))return [];
    return (target.sources??[]).flatMap(source=>{
      const sample=frequency(book,source,item);
      if(!sample)return [];
      const key=source.location+"/"+bossKey(source);
      attempts.set(key,{...source,rare:sample.rare});
      const duration=Number(minutes[key]);
      const mean=Number.isSafeInteger(duration)&&duration>=1&&duration<=1440?(
        "seen" in sample?duration*sample.kills/sample.seen:duration*100/sample.percent
      ):null;
      return [{key,source,slot:target.slot,sample,mean}];
    });
  });
  estimates.sort((a,b)=>(a.mean??Infinity)-(b.mean??Infinity));
  return {attempts,estimates};
}

// Only send the measurements used by this result to a browser.
export function selectedRates(book:FrequencyBook,targets:Target[]){
  const result:FrequencyBook={};
  for(const {item,sources} of targets){
    if(!item?.id)continue;
    for(const src of sources??[]){
      if(!frequency(book,src,item))continue;
      const place=book[src.location];
      const key=bossKey(src)+"/"+item.id;
      const zone=result[src.location]??={source:place.source,samples:{}};
      if(place.raid){
        (zone.raid??={})[key]=place.raid[key];
      }else if(place.wowhead?.[key]){
        (zone.wowhead??={})[key]=place.wowhead[key];
      }else if(place.counts?.[key]){
        (zone.counts??={})[key]=place.counts[key];
      }else zone.samples[key]=place.samples[key];
    }
  }
  return result;
}
