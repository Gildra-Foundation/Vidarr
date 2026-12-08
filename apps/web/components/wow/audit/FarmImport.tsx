import {useState} from "react";
import type {Resources} from "@/lib/wow/gearFarm/resources";
import styles from "./gearFarmPlanner.module.css";
export function FarmImport({character,importId,change,ru,disabled}:{character:string;importId?:string;
  change:(snapshot?:{importId:string;resources:Resources})=>void;ru:boolean;disabled:boolean}) {
  const [text,setText]=useState(""),[message,setMessage]=useState(""),[busy,setBusy]=useState(false);
  async function send(clear=false) {
    setBusy(true);
    try {
      const res=await fetch("/api/wow/gear-inventory?character="+encodeURIComponent(character),{
        method:"POST",body:clear?"clear":text,headers:{"Content-Type":"text/plain","X-Export-Timezone":Intl.DateTimeFormat().resolvedOptions().timeZone},signal:AbortSignal.timeout(15000)});
      if(!res.ok)throw new Error();
      const data=await res.json();
      setText("");
      change(clear?undefined:{importId:data.importId,resources:data.resources});
      setMessage(clear?"":(ru?"Сумки и банк":"Bags and bank")+" · "+data.bags+" / "+(ru?"Хранилище":"Vault")+" · "+data.vault+
        " / "+(ru?"Пропущено":"Skipped")+" · "+data.skipped);
    } catch {setMessage(ru?"Не удалось обновить импорт. Проверьте текст /simc.":"Could not update inventory. Check the /simc text.");}
    finally {setBusy(false);}
  }
  return <details className={styles.moreTargets}><summary>{ru?"Сумки и банк":"Bags and bank"}{importId?" ✓":""}</summary>
    <p>{ru?"Откройте банк в игре, введите /simc и вставьте экспорт этого персонажа. Импорт на 24 часа заменит запас гербов и зарядов. Удаление обнулит его.":"Open your bank, run /simc and paste this character’s export. Import replaces crest and charge balances for 24 hours. Removing the import clears them."}</p>
    <textarea aria-label="SimC" maxLength={262144} style={{width:"100%"}} value={text} onChange={e=>setText(e.target.value)}/>
    <button className={styles.filter} type="button" disabled={disabled||busy||!text.trim()} onClick={()=>void send()}>{ru?"Импортировать":"Import"}</button>
    {importId&&<button className={styles.filter} type="button" disabled={disabled||busy} onClick={()=>void send(true)}>{ru?"Удалить импорт":"Remove import"}</button>}
    {message&&<p role="status">{message}</p>}
  </details>;
}
