"use client";
import { visualCopy } from "./visualCopy";
import { useEffect, useState } from "react";
import type { CharacterAuditSnapshot } from "@/lib/wow/characterAudit";
import type { Hero } from "@/lib/arcana/model";
import { foreverWireSlots } from "@/lib/wow/gear/slots";
import { EquipmentItem } from "./EquipmentItem";
import { foreverIconUrl, type ForeverRecord, foreverRecordPath } from "@/lib/forever/database/contract";
import styles from "./dashboard.module.css";

export function useSnapshot(hero:Hero|undefined, ru:boolean) {
  const [result,setResult] = useState<{id:string;ru:boolean;snapshot:CharacterAuditSnapshot|null}>();
  const id = hero?.id;
  useEffect(()=>{
    if (!id) return;
    const controller = new AbortController();
    fetch("/api/wow/characters/"+id,{method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({locale:ru?"ru":"en"}),signal:controller.signal})
      .then(r=>r.json()).then(data=>{if (!controller.signal.aborted) setResult({id,ru,snapshot:data.snapshot??null});})
      .catch(()=>{if (!controller.signal.aborted) setResult({id,ru,snapshot:null});});
    return ()=>controller.abort();
  },[id,ru]);
  return result && result.id===id && result.ru===ru ? result.snapshot : undefined;
}

export function RetailGear({snapshot,ru,id}:{snapshot?:CharacterAuditSnapshot|null;ru:boolean;id:string}) {
  const href = (ru?"/ru":"")+"/wow/characters/"+id;
  return <>
    <a href={href+"#upgrades"}>{visualCopy[ru?"ru":"en"].audit} →</a>
    {snapshot && <div className={styles.grid}>{snapshot.gear.map((item,i)=>
      <EquipmentItem key={i} ru={ru} slot={item.slot} name={item.name} icon={item.iconUrl}
        level={item.itemLevel} details={item.details} href={item.href}/>
    )}</div>}
  </>;
}

export const slotRu = ["Голова","Шея","Плечи","Спина","Грудь","Запястья","Кисти рук","Пояс","Ноги","Ступни","Кольцо 1","Кольцо 2","Аксессуар 1","Аксессуар 2","Правая рука","Левая рука","Дальний бой"];
type Equipped = ForeverRecord["name"] & Pick<ForeverRecord,"level"|"quality"|"localIcon"|"icon"|"attributes"|"requiredLevel">;
type Player = { equipment?: {items?: {id?:number}[]} };
export function ForeverGear({hero,ru}:{hero:Hero;ru:boolean}) {
  const profile = hero.profile as { raid?:{parties?:{players?:Player[]}[]};player?:Player };
  const player = profile.raid?.parties?.[0]?.players?.[0] ?? profile.player;
  const items = player?.equipment?.items;
  const ids = foreverWireSlots.map((_,i)=>Number(items?.[i]?.id)).filter(id=>id>0 && Number.isSafeInteger(id));
  const query = ids.join(",");
  const [names,setNames] = useState<Record<string,Equipped|null>>({});
  useEffect(()=>{
    if (!query) return;
    const controller = new AbortController();
    fetch("/api/wow/forever/equipped?items="+query,{signal:controller.signal})
      .then(async r=>{if (r.ok) setNames(await r.json());}).catch(()=>{ /* Keep the item links. */ });
    return ()=>controller.abort();
  },[query]);
  return <>
    <a href={(ru?"/ru":"")+"/wow/forever/auction"}>{visualCopy[ru?"ru":"en"].upgrades} →</a>
    <div className={styles.grid}>{foreverWireSlots.map((slot,i)=>{
      const id = Number(items?.[i]?.id);
      const record = names[id];
      return <EquipmentItem key={slot} slot={ru?slotRu[i]:slot} ru={ru}
        name={ids.includes(id) ? record?.[ru?"ru":"en"] || record?.en || (visualCopy[ru?"ru":"en"].item)+id : ""}
        href={ids.includes(id)?foreverRecordPath("item",id,ru?"ru":"en"):undefined}
        icon={record?.localIcon ?? foreverIconUrl(record?.icon)}
        level={record?.level} required={record?.requiredLevel} quality={record?.quality} attributes={record?.attributes}/>;
    })}</div>
  </>;
}
