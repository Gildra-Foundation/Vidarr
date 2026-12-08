import {GearComparison} from "../shared/GearComparison";
import {useRef, useState} from "react";
import type {SavedFarm} from "@/lib/wow/gearFarm/library";
import {farmRecoveryUrl, type GearFarmScope} from "@/lib/wow/gearFarm/recovery";
import styles from "./gearFarmPlanner.module.css";
import tools from "./characterTools.module.css";

export function FarmLibrary({scope, jobId, choice, ru, disabled, open}: {
  scope: GearFarmScope; jobId?: string; choice?: SavedFarm["choice"];
  ru: boolean; disabled: boolean; open: (row: SavedFarm)=>void;
}) {
  const [rows,setRows] = useState<SavedFarm[]>([]);
  const [chosen,setChosen]=useState<string[]>([]);
  const [a,b]=chosen.map(id=>rows.find(r=>r.id===id));
  const [name,setName] = useState("");
  const [busy,setBusy] = useState(false);
  const [failed,setFailed] = useState(false);
  const pending = useRef(false);
  async function update(method: "GET"|"POST"|"DELETE", id?: string) {
    if (pending.current) return;
    pending.current = true;
    setBusy(true);
    setFailed(false);
    try {
      const url = farmRecoveryUrl(scope);
      const response = await fetch(method==="GET" ? url+"&library=1" : method==="DELETE" ?
        url+"&savedId="+encodeURIComponent(id!) : "/api/wow/gear-farm-plans", {
        method, cache:"no-store", signal:AbortSignal.timeout(15000),
        ...(method==="POST" ? {headers:{"Content-Type":"application/json"},
          body:JSON.stringify({...scope,saveJobId:jobId,label:name.trim(),choice})} : {})
      });
      if (!response.ok) throw new Error();
      if (method==="DELETE") {setRows(old=>old.filter(row=>row.id!==id));setChosen(old=>old.filter(i=>i!==id));}
      else {
        const {saved} = await response.json();
        if (!Array.isArray(saved)) throw new Error();
        setRows(saved);
        if (method==="POST") setName("");
      }
    } catch { setFailed(true); }
    finally { pending.current=false; setBusy(false); }
  }
  return <details className={styles.moreTargets} data-farm-library onToggle={e=>{if(e.currentTarget.open)void update("GET");}}>
    <summary>{ru?"Сохранённые подборы":"Saved searches"}</summary>
    <small>{ru?"До 6 подборов для этой экипировки на 7 дней. Если цены или неделя изменились, запустим новый расчёт.":"Up to 6 searches for this gear for 7 days. Changed prices or a weekly reset trigger a new search."}</small>
    {jobId && rows.length<6 && <div className={tools.actions}>
      <label className={tools.field}>{ru?"Название":"Name"}<input maxLength={48} value={name} onChange={e=>setName(e.target.value)}/></label>
      <button type="button" className={styles.filter} disabled={disabled||busy||!name.trim()} onClick={()=>void update("POST")}>{ru?"Сохранить":"Save"}</button>
    </div>}
    {rows.map(row=><div key={row.id} className={styles.filters}>
      <button className={styles.filter} style={{overflowWrap:"anywhere",whiteSpace:"normal"}} type="button" disabled={disabled||busy} onClick={()=>open(row)}>{row.label}</button>
      {row.snapshot && <label className={styles.enhance}><input type="checkbox" checked={chosen.includes(row.id)}
        disabled={chosen.length>=2&&!chosen.includes(row.id)} onChange={()=>setChosen(old=>old.includes(row.id)?old.filter(i=>i!==row.id):[...old,row.id])}/>
        {ru?"Сравнить":"Compare"}</label>}
      <button className={tools.quiet} type="button" disabled={busy} aria-label={(ru?"Удалить ":"Delete ")+row.label} onClick={()=>void update("DELETE",row.id)}>{ru?"Удалить":"Delete"}</button>
    </div>)}
    {a?.snapshot && b?.snapshot && <GearComparison left={{label:a.label,snapshot:a.snapshot}} right={{label:b.label,snapshot:b.snapshot}} ru={ru}/>}
    {failed ? <span role="alert">{ru?"Не удалось обновить список. Открой его снова.":"Could not update the list. Reopen to retry."}</span> :
      !busy && !rows.length && <small>{ru?"Пока нет сохранённых подборов":"No saved searches yet"}</small>}
  </details>;
}
