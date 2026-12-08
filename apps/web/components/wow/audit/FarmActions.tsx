import {RouteJournal} from "../shared/RouteJournal";
import {isConfirmedFarmUpgrade} from "@/lib/wow/gearFarm/recommendations";
import {useProgress} from "@/lib/wow/gear/useProgress";
import {useState} from "react";
import {actionList,dungeonPriority,otherSources} from "@/lib/wow/gearFarm/itinerary";
import type {GearFarmResult,FarmTarget} from "@/lib/wow/gearFarm/types";
import {formatGold} from "./auctionFormat";
import {expense} from "./FarmResources";
import styles from "./gearFarmPlanner.module.css";
import tools from "./characterTools.module.css";

export function useFarmChecks(key:string) {
  return useProgress("retail",key);
}
export function FarmTodo({result,ru,checks}:{result:GearFarmResult;ru:boolean;checks:ReturnType<typeof useFarmChecks>}) {
  const {done}=checks;
  const [copied,setCopied]=useState(""), [manual,setManual]=useState("");
  const order=dungeonPriority(result.activities,done);
  const text=actionList(result,done,ru,n=>formatGold(n,ru?"ru":"en"),t=>expense(t,ru));
  return <>
    {text && <button className={tools.quiet} data-copy-plan type="button" onClick={async()=>{
      try{await navigator.clipboard.writeText(text);setCopied(text);setManual("");}catch{setManual(text);}
    }}>{text===copied ? ru?"Скопировано":"Copied" : ru?"Скопировать маршрут и покупки":"Copy route and shopping list"}</button>}
    {text && manual===text && <textarea readOnly aria-label={ru?"Список для копирования":"List to copy"} value={text} onFocus={e=>e.currentTarget.select()}/>}
    {!result.settings?.vault && order.length>0 && <RouteJournal sync={checks} key={result.checkedAt} ru={ru} places={order.map(({activity})=>({
      id:activity.id,name:activity.name,items:[...new Map(activity.targets.filter(t=>!done.includes(t.itemId)&&(isConfirmedFarmUpgrade(t)||t.roleGain))
        .map(t=>{const id=t.tokenId??t.catalyst?.itemId??t.itemId;return [id,{id,name:t.tokenName??t.catalyst?.name??t.name}];})).values()]
    }))}/>}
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
    <label className={styles.enhance}><input type="checkbox" disabled={checks.busy} checked={checks.done.includes(target.itemId)} onChange={()=>checks.toggle(target.itemId)}/>
      {ru?"Уже получил":"Obtained"}</label>
    {checks.failed && <small role="status">{ru?"Проверьте отметки и повторите изменение.":"Review the latest checks and retry."}</small>}
    {!!alternatives.length && <details className={styles.moreTargets}><summary>{ru?"Где ещё":"Other sources"} · {alternatives.length}</summary>
      {alternatives.map(line=><div key={line}>{line}</div>)}</details>}
  </>;
}
