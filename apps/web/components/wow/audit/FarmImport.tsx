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
        " / "+(ru?"Пропущено":"Skipped")+" · "+data.skipped+
        (data.npcPrices!==undefined?" / "+(ru?"Цены NPC":"NPC prices")+" · "+data.npcPrices:""));
    } catch {setMessage(ru?"Не удалось обновить импорт. Проверьте текст и дату экспорта /simc.":"Could not update inventory. Check the /simc text and export date.");}
    finally {setBusy(false);}
  }
  return <details className={styles.moreTargets}><summary>{ru?"Сумки и банк":"Bags and bank"}{importId?" ✓":""}</summary>
    <p>{ru?"Для банка введите /simc у банкира. Для цен в гербах откройте окно улучшения и введите /simc debug. Вставьте свежий экспорт. Он заменит предыдущие данные на срок до 24 часов. Удаление обнулит запас.":"Run /simc at the bank or /simc debug with the upgrade window open for crest prices. Paste a fresh export. It replaces the previous import for up to 24 hours. Removing it clears balances."}</p>
    <textarea aria-label="SimC" maxLength={262144} style={{width:"100%"}} value={text} onChange={e=>setText(e.target.value)}/>
    <button className={styles.filter} type="button" disabled={disabled||busy||!text.trim()} onClick={()=>void send()}>{ru?"Импортировать":"Import"}</button>
    {importId&&<button className={styles.filter} type="button" disabled={disabled||busy} onClick={()=>void send(true)}>{ru?"Удалить импорт":"Remove import"}</button>}
    {message&&<p role="status">{message}</p>}
  </details>;
}
