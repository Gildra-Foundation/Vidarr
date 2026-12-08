import {useState,useSyncExternalStore} from "react";
import {actionList,dungeonPriority,otherSources} from "@/lib/wow/gearFarm/itinerary";
import type {GearFarmResult,FarmTarget} from "@/lib/wow/gearFarm/types";
import {formatGold} from "./auctionFormat";
import {expense} from "./FarmResources";
import styles from "./gearFarmPlanner.module.css";
import tools from "./characterTools.module.css";

const eventName="gildra:farm-done";
const memory=new Map<string,string>();
function subscribe(fn:()=>void) {
  window.addEventListener(eventName,fn);
  window.addEventListener("storage",fn);
  return ()=>{window.removeEventListener(eventName,fn);window.removeEventListener("storage",fn);};
}
export function useFarmChecks(key:string) {
  const name="gildra:obtained:"+key;
  const raw=useSyncExternalStore(subscribe,()=>{
    try{return memory.get(name)??localStorage.getItem(name)??"";}catch{return memory.get(name)??"";}
  },()=>"");
  const done=raw.split(",").map(Number).filter(n=>Number.isSafeInteger(n)&&n>0);
  return {done,toggle(id:number){
    const value=(done.includes(id)?done.filter(n=>n!==id):[...done,id]).join(",");
    try{localStorage.setItem(name,value);memory.delete(name);}catch{memory.set(name,value);}
    window.dispatchEvent(new Event(eventName));
  }};
}
export function FarmTodo({result,ru,done}:{result:GearFarmResult;ru:boolean;done:number[]}) {
  const [copied,setCopied]=useState(""), [manual,setManual]=useState("");
  const order=dungeonPriority(result.activities,done);
  const text=actionList(result,done,ru,n=>formatGold(n,ru?"ru":"en"),t=>expense(t,ru));
  return <>
    {text && <button className={tools.quiet} data-copy-plan type="button" onClick={async()=>{
      try{await navigator.clipboard.writeText(text);setCopied(text);setManual("");}catch{setManual(text);}
    }}>{text===copied ? ru?"Скопировано":"Copied" : ru?"Скопировать маршрут и покупки":"Copy route and shopping list"}</button>}
    {text && manual===text && <textarea readOnly aria-label={ru?"Список для копирования":"List to copy"} value={text} onFocus={e=>e.currentTarget.select()}/>}
    {!result.settings?.vault && order.length>0 && <details className={styles.moreTargets} data-farm-priority>
      <summary>{ru?"Куда идти сначала":"Where to start"} · {order[0].activity.name}</summary>
      <div className={styles.steps}>{order.map(({activity,count},index)=><div className={styles.step} key={activity.id}>
        <span>{index+1}. {activity.name}</span>{ru?"Полезных предметов":"Useful drops"} · {count}</div>)}</div>
    </details>}
  </>;
}
export function ItemActions({result,ru,target,source,checks}:{result:GearFarmResult;ru:boolean;target:FarmTarget;source:string;checks:ReturnType<typeof useFarmChecks>}) {
  const alternatives=otherSources(result.activities,source,target,t=>expense(t,ru));
  return <>
    <label className={styles.enhance}><input type="checkbox" checked={checks.done.includes(target.itemId)} onChange={()=>checks.toggle(target.itemId)}/>
      {ru?"Уже получил":"Obtained"}</label>
    {!!alternatives.length && <details className={styles.moreTargets}><summary>{ru?"Где ещё":"Other sources"} · {alternatives.length}</summary>
      {alternatives.map(line=><div key={line}>{line}</div>)}</details>}
  </>;
}
