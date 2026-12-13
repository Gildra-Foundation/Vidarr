"use client";
import type {useProgress} from "@/lib/wow/gear/useProgress";
import {useId,useState} from "react";
import {AtlasButton} from "@gildra/atlas-ui/AtlasButton";
import {AtlasSelect,AtlasCheckbox,AtlasInput} from "@gildra/atlas-ui/AtlasField";
import {observedRoute,type Destination,type Visit} from "@/lib/wow/gear/routes";
import {routeJournalCopy} from "./RouteJournalCopy";

export function RouteJournal({places,ru,sync}:{places:Destination[];ru:boolean;sync?:ReturnType<typeof useProgress>}) {
  const [local,setLog]=useState<Visit[]>([]);
  const log=sync?.visits??local;
  const [location,setLocation]=useState(""),[drops,setDrops]=useState<number[]>([]),[time,setTime]=useState("");
  const id=useId(),active=places.find(x=>x.id===location)??places[0];
  const lang=ru?"ru":"en",c=routeJournalCopy[lang];
  const fmt=(n:number)=>n.toLocaleString(lang,{maximumFractionDigits:1});
  if(!active)return null;
  const rows=observedRoute(places,log);
  const last=log.at(-1);
  const count=rows.reduce((n,r)=>n+r.runs,0);
  const tracked=active.items.map(x=>x.id);
  return <details data-route-journal style={{minWidth:0}}>
    <summary>{c.title} · {count}</summary>
    <p>{c.basis} {sync?c.saved:c.local}</p>
    {sync?.failed&&<p role="status">{c.failed}</p>}
    <AtlasSelect aria-label={c.title} value={active.id} onChange={e=>{setLocation(e.target.value);setDrops([]);}}>
      {places.map(p=><option key={p.id} value={p.id}>{p.name}</option>)}
    </AtlasSelect>
    <label>{c.minutes}<AtlasInput type="number" value={time} min={1} max={1440} step={1} onChange={e=>setTime(e.target.value)}/></label>
    <fieldset><legend>{c.loot}</legend>
      {active.items.map(x=><AtlasCheckbox key={x.id} id={id+x.id} label={x.name} checked={drops.includes(x.id)}
        onCheckedChange={on=>setDrops(old=>on?[...old,x.id]:old.filter(i=>i!==x.id))}/>)}
    </fieldset>
    <AtlasButton type="button" disabled={sync?.busy||log.length>=512||tracked.length>128||!Number.isInteger(+time)||+time<1||+time>1440} onClick={()=>{
      const visit={id:active.id,tracked,seconds:+time*60,drops:drops.filter(n=>active.items.some(x=>x.id===n))};
      if(sync)sync.record(visit);else setLog(old=>[...old,visit]);setDrops([]);setTime("");
    }}>{c.add}</AtlasButton>
    {last&&places.some(p=>p.id===last.id)&&<AtlasButton type="button" variant="ghost" disabled={sync?.busy} onClick={()=>sync?sync.record("undo"):setLog(old=>old.slice(0,-1))}>{c.undo}</AtlasButton>}
    <ol aria-live="polite">{rows.map(p=><li key={p.id}>{p.name} · {p.rate===null||p.average===null?c.none:
      <>{p.successes}/{p.runs} ({fmt(100*p.rate)}%) · {fmt(p.average/60)} {c.run} · {p.timePerSuccess===null?c.unknown:fmt(p.timePerSuccess/60)+" "+c.per}</>}</li>)}</ol>
  </details>;
}
