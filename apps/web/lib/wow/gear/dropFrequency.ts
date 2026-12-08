// NeverFF reports a rounded percentage per boss kill. Do not infer the raw
// number of drops, the player's loot share or the joint chance of two targets.
export type FrequencyBook=Record<string,{source:string;samples:Record<string,number[]>}>;
export type DropSource={location:string;zone:string;boss:string;npcId:number;evidence:string};
type Target={slot:string;item?:{id?:number;randomSuffix?:number};sources?:DropSource[]};

export function frequency(book:FrequencyBook,src:DropSource,item:Target["item"]){
  if(!item?.id||item.randomSuffix||!Object.hasOwn(book,src.location))return;
  const place=book[src.location];
  const sample=place.samples[src.npcId+"/"+item.id];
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
      const key=source.location+"/"+source.npcId;
      attempts.set(key,{...source,rare:sample.rare});
      const duration=Number(minutes[key]);
      const mean=Number.isSafeInteger(duration)&&duration>=1&&duration<=1440?duration*100/sample.percent:null;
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
      const key=src.npcId+"/"+item.id;
      const zone=result[src.location]??={source:place.source,samples:{}};
      zone.samples[key]=place.samples[key];
    }
  }
  return result;
}
