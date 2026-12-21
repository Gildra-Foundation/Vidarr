"use client";
import {useState} from "react";
import {AtlasButton} from "@gildra/atlas-ui/AtlasButton";
import {AtlasInput} from "@gildra/atlas-ui/AtlasField";
import type {CombatPolicy} from "@/lib/wow/gear/combatPolicy";
import {abilities,label,conditionSummary} from "./combatCopy";
import styles from "./combat.module.css";

type Reading={
  scope:string; market?:string; policy?:CombatPolicy;
  encounter:{scenario:string;fightLengthSeconds:number;targets:number};
  baseline:number; se?:number; dps:number; cost:number; changes:string[];
  gainSE?:number; margin?:number; confidence?:number;
};
type Entry=Reading & {name:string};

// Keep only explicit pins in this mounted picker. Never attribute a recovered result to the current form.
export function CombatComparison({result,ru,edition}:{edition:CombatPolicy["edition"];result?:Reading;ru:boolean}) {
  const [rows,store]=useState<Entry[]>([]);
  const [name,rename]=useState("");
  const t=(en:string,r:string)=>ru?r:en;
  if(!result&&!rows.length)return null;
  const format=(n:number,signed=false)=>n.toLocaleString(ru?"ru":"en",{maximumFractionDigits:2,signDisplay:signed?"exceptZero":"auto"});
  const reference=rows[0];
  const mode=(r:Reading)=>r.policy?r.policy.mode==="priority"?t("Priorities","Приоритеты"):t("Ability set","Набор способностей"):t("Standard","Стандартная");
  function pin(){
    if(!result||rows.length>=8)return;
    const entry={...result,name:name.trim()||mode(result)};
    store([...rows,entry]);rename("");
  }
  return <details className={styles.editor} data-combat-comparison>
    <summary>{t("Compare rotations","Сравнить ротации")} · {rows.length} / 8</summary>
    <div className={styles.stack}>
      <small>{t("Pin this result, switch profiles and run the same search again. The first row is the reference. Pins last until you leave this picker.",
        "Закрепите результат, выберите другой профиль и повторите подбор. Первая строка служит для сравнения. Результаты хранятся до выхода из подбора.")}</small>
      {result&&<div className={styles.bar}>
        <AtlasInput aria-label={t("Result name","Название результата")} maxLength={48} placeholder={mode(result)} value={name} onChange={e=>rename(e.target.value)}/>
        <AtlasButton size="sm" onClick={pin} disabled={rows.length>=8}>{t("Pin result","Закрепить результат")} · {format(result.dps)} DPS</AtlasButton>
      </div>}
      {rows.map((r,i)=>{
        const same=r.scope===reference.scope;
        const gain=r.dps-r.baseline;
        const delta=(n:number,base:number)=>format(n-base,true)+" DPS"+(base>0?" ("+format((n/base-1)*100,true)+"%)":"");
        const e=r.encounter;
        const scenario=e.scenario==="aoe"?t("Multiple targets","Несколько целей"):e.scenario==="execute"?(edition==="forever"?t("Execute","Добивание"):t("Bloodlust at 20%","Жажда крови при 20%")):
          e.scenario==="profile"?t("Imported","Из профиля"):t("Single target","Одна цель");
        const catalog=r.policy&&abilities(r.policy.edition,r.policy.spec);
        return <section className={styles.stack} key={i}>
          <div className={styles.bar}><strong>{i+1}. {r.name}</strong>
            {i>0&&<AtlasButton size="sm" variant="ghost" onClick={()=>store([r,...rows.filter(x=>x!==r)])}>{t("Use as reference","Взять за основу")}</AtlasButton>}
            <AtlasButton size="sm" variant="ghost" onClick={()=>store(rows.filter(x=>x!==r))}>{t("Remove","Убрать")}</AtlasButton></div>
          <small>{mode(r)} · {scenario} · {e.fightLengthSeconds} {t("s","с")} · {t("Targets","Целей")} {e.targets}{r.policy?.reactionMs&&" · "+t("Reaction ","Реакция ")+r.policy.reactionMs+t(" ms"," мс")}</small>
          {r.policy&&<>
            <small>{r.policy.rules.map(rule=>{
              const name=catalog?.find(b=>b.key===rule.ability)?.name[ru?"ru":"en"]??rule.ability;
              return rule.conditions.length?name+" ("+conditionSummary(rule.conditions,ru)+")":name;
            }).join(" · ")}</small>
            <small>{[r.policy.trinkets?t("Active trinkets","Аксессуары включены"):t("Trinkets off","Аксессуары выключены"),
              r.policy.consumables?t("Consumables on","Расходники включены"):t("Consumables off","Расходники выключены"),
              ...r.policy.buffs.map(key=>label(key,ru))].join(" · ")}</small>
          </>}
          {!same?<strong>{t("Different character, gear or search settings. Deltas hidden.","Другой персонаж, экипировка или настройки поиска. Разницы скрыты.")}</strong>
            :i>0&&(reference.market!==r.market||JSON.stringify(e)!==JSON.stringify(reference.encounter))?
              <strong>{t("Market or encounter changed. These differences include other effects.","Изменился рынок или бой. На разницу повлияла не только ротация.")}</strong>:null}
          <div>{t("Equipped","Надето")} · {format(r.baseline)} DPS {r.se!==undefined&&"± "+format(r.se)+" SE"}
            {same&&i>0&&" · Δ "+delta(r.baseline,reference.baseline)}</div>
          <div>{t("Recommended","Рекомендация")} · {format(r.dps)} DPS {same&&i>0&&" · Δ "+delta(r.dps,reference.dps)}</div>
          <div>{t("Gear gain","Прирост от вещей")} · {format(gain,true)} DPS {r.gainSE!==undefined&&"± "+format(r.gainSE)+" SE"}
            {r.margin!==undefined&&"± "+format(r.margin)+(r.confidence?" ("+r.confidence+"%)":"")}
            {r.cost>0&&" · "+format(gain*10000/r.cost)+" DPS / "+t("gold","зол.")}</div>
          <small>{r.changes.join(" · ")||t("No swaps","Без замен")}</small>
          {same&&i>0&&<small>{t("Change in gear gain","Разница в приросте")} · {format(gain-reference.dps+reference.baseline,true)} DPS
            {" · "+t("Different swaps","Различия в заменах")+" · "+([...reference.changes.filter(x=>!r.changes.includes(x)).map(x=>"− "+x),
              ...r.changes.filter(x=>!reference.changes.includes(x)).map(x=>"+ "+x)].join(" · ")||"—")}</small>}
        </section>;
      })}
      {!!rows.length&&<small>{t("SE is the standard error. Gear margins apply within a run. Differences between runs are estimates with no significance test.",
        "SE означает стандартную ошибку. Погрешность прироста относится к одному расчёту. Статистическая значимость различий между расчётами не проверялась.")}</small>}
    </div>
  </details>;
}
