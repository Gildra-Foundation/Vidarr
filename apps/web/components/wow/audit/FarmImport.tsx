import {useState} from "react";
import type {GearFarmSettings} from "@/lib/wow/gearFarm/types";
import styles from "./gearFarmPlanner.module.css";
export function FarmImport({character,settings,change,ru,disabled}:{character:string;settings:GearFarmSettings;
  change:(s:GearFarmSettings)=>void;ru:boolean;disabled:boolean}) {
  const [text,setText]=useState(""),[message,setMessage]=useState(""),[busy,setBusy]=useState(false);
  async function send(clear=false) {
    setBusy(true);
    try {
      const res=await fetch("/api/wow/gear-inventory?character="+encodeURIComponent(character),{
        method:"POST",body:clear?"clear":text,headers:{"Content-Type":"text/plain","X-Export-Timezone":Intl.DateTimeFormat().resolvedOptions().timeZone},signal:AbortSignal.timeout(15000)});
      if(!res.ok)throw new Error();
      const data=await res.json();
      setText("");
      change({...settings,...data.resources,importId:data.importId});
      setMessage(clear?"":(ru?"Сумки и банк":"Bags and bank")+" · "+data.bags+" / "+(ru?"Хранилище":"Vault")+" · "+data.vault+
        " / "+(ru?"Пропущено":"Skipped")+" · "+data.skipped);
    } catch {setMessage(ru?"Не удалось обновить импорт. Проверьте текст /simc.":"Could not update inventory. Check the /simc text.");}
    finally {setBusy(false);}
  }
  return <details className={styles.moreTargets}><summary>{ru?"Сумки и банк":"Bags and bank"}{settings.importId?" ✓":""}</summary>
    <p>{ru?"Откройте банк в игре, введите /simc и вставьте экспорт этого персонажа. Гербы и заряды из экспорта заменят введённый запас. Данные доступны 24 часа.":"Open your bank, run /simc and paste this character’s export. Exported crests and charges replace manual balances. Available for 24 hours."}</p>
    <textarea aria-label="SimC" maxLength={262144} style={{width:"100%"}} value={text} onChange={e=>setText(e.target.value)}/>
    <button className={styles.filter} type="button" disabled={disabled||busy||!text.trim()} onClick={()=>void send()}>{ru?"Импортировать":"Import"}</button>
    {settings.importId&&<button className={styles.filter} type="button" disabled={disabled||busy} onClick={()=>void send(true)}>{ru?"Удалить импорт":"Remove import"}</button>}
    {message&&<p role="status">{message}</p>}
  </details>;
}
