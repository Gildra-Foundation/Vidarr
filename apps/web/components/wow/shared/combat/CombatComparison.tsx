"use client";
import {useState} from "react";
import {AtlasButton} from "@gildra/atlas-ui/AtlasButton";
import {AtlasInput} from "@gildra/atlas-ui/AtlasField";
import type {CombatPolicy} from "@/lib/wow/gear/combatPolicy";
import {replayUncertainty,type ReplayRow} from "@/lib/wow/gear/replayUncertainty";
import {rotationDifferences,type RotationSwap} from "@/lib/wow/gear/rotationSwaps";
import {abilities,label,conditionSummary} from "./combatCopy";
import styles from "./combat.module.css";

export type CrossResult = {
  iterations:number;
  rows:ReplayRow[];
};

async function retailReplay(ids:[string,string]):Promise<CrossResult>{
  const response=await fetch("/api/wow/gear-replay",{method:"POST",cache:"no-store",
    headers:{"Content-Type":"application/json"},body:JSON.stringify(ids),signal:AbortSignal.timeout(210000)});
  if(!response.ok)throw new Error("Simulation unavailable");
  return response.json();
}

export type ReplayGoals=["bestDps"|"bestValue","bestDps"|"bestValue"];
type Gear={dps:number;cost:number;changes:RotationSwap[];gainSE?:number};
type Reading=Gear & {
  valueSet?:Gear;
  jobId?:string;
  replay?:(ids:[string,string],goals:ReplayGoals)=>Promise<CrossResult>;
  scope:string; market?:string; policy?:CombatPolicy;
  encounter:{scenario:string;fightLengthSeconds:number;targets:number};
  baseline:number; se?:number;
  margin?:number; confidence?:number;
};
type Entry=Reading & {name:string;goal:ReplayGoals[0]};

function differentConditions(a:Reading,b:Reading) {
  const x=a.policy,y=b.policy;
  // Standard preparation depends on the imported profile and native APL.
  // We cannot assume its consumables and buffs match an explicit selection.
  return a.market!==b.market||a.encounter.scenario!==b.encounter.scenario||
    a.encounter.targets!==b.encounter.targets||a.encounter.fightLengthSeconds!==b.encounter.fightLengthSeconds||
    x?.reactionMs!==y?.reactionMs||x?.queueLagMs!==y?.queueLagMs||x?.movementYards!==y?.movementYards||
    x?.invulnerableSeconds!==y?.invulnerableSeconds||x?.trinkets!==y?.trinkets||x?.consumables!==y?.consumables||x?.buffs.join(",")!==y?.buffs.join(",");
}

// Keep only explicit pins in this mounted picker. Never attribute a recovered result to the current form.
export function CombatComparison({result,ru,edition,slotName}:{slotName:(slot:string)=>string;edition:CombatPolicy["edition"];result?:Reading;ru:boolean}) {
  const [rows,store]=useState<Entry[]>([]);
  const [pending,wait]=useState(false);
  const [cross,show]=useState<{a:Entry;b:Entry;result?:CrossResult}>();
  async function measure(a:Entry,b:Entry){
    const replay=a.replay??b.replay;
    if(!a.jobId||!b.jobId||!replay||pending)return;
    wait(true);
    show(undefined);
    try {
      show({a,b,result:await replay([a.jobId,b.jobId],[a.goal,b.goal])});
    } catch {
      show({a,b});
    } finally {wait(false);}
  }
  const [name,rename]=useState("");
  const t=(en:string,r:string)=>ru?r:en;
  if(!result&&!rows.length)return null;
  const format=(n:number,signed=false)=>n.toLocaleString(ru?"ru":"en",{maximumFractionDigits:2,signDisplay:signed?"exceptZero":"auto"});
  const swapLabel=(s:RotationSwap)=>s.slot?slotName(s.slot)+" · "+s.description:s.description;
  const reference=rows[0];
  const mode=(r:Reading)=>r.policy?r.policy.mode==="priority"?t("Priorities","Приоритеты"):t("Ability set","Набор способностей"):t("Standard","Стандартная");
  const value=result?.valueSet;
  const distinct=value&&result&&rotationDifferences(result.changes,value.changes,swapLabel,"").length>0;
  const objective=(goal:ReplayGoals[0])=>goal==="bestValue"?t("Gain per gold","Прирост за золото"):t("Maximum DPS","Максимум DPS");
  function pin(goal:ReplayGoals[0]){
    if(!result||rows.length>=8)return;
    const entry={...result,...(goal==="bestValue"?value:{}),goal,replay:edition==="retail"?retailReplay:result.replay,name:name.trim()||mode(result)};
    store([...rows,entry]);rename("");
  }
  return <details className={styles.editor} data-combat-comparison>
    <summary>{t("Compare rotations","Сравнить ротации")} · {rows.length} / 8</summary>
    <div className={styles.stack}>
      <small>{t("Pin this result, switch profiles and run the same search again. The first row is the reference. Pins last until you leave this picker.",
        "Закрепите результат, выберите другой профиль и повторите подбор. Первая строка служит для сравнения. Результаты хранятся до выхода из подбора.")}</small>
      {result&&<div className={styles.bar}>
        <AtlasInput aria-label={t("Result name","Название результата")} maxLength={48} placeholder={mode(result)} value={name} onChange={e=>rename(e.target.value)}/>
        <AtlasButton size="sm" onClick={()=>pin("bestDps")} disabled={rows.length>=8}>{distinct?objective("bestDps"):t("Pin result","Закрепить результат")} · {format(result.dps)} DPS</AtlasButton>
        {distinct&&value&&<AtlasButton size="sm" onClick={()=>pin("bestValue")} disabled={rows.length>=8}>{objective("bestValue")} · {format(value.dps)} DPS</AtlasButton>}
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
          <small>{mode(r)}{r.valueSet&&" · "+objective(r.goal)} · {scenario} · {e.fightLengthSeconds} {t("s","с")} · {t("Targets","Целей")} {e.targets}{r.policy?.reactionMs&&" · "+t("Reaction ","Реакция ")+r.policy.reactionMs+t(" ms"," мс")}</small>
          {r.policy?.queueLagMs&&<small>{t("Mean queue delay","Средняя задержка очереди")} · {r.policy.queueLagMs}{t(" ms"," мс")}</small>}
          {r.policy?.invulnerableSeconds&&<small>{t("Main target immune, no switch","Неуязвимость основной цели без смены цели")} · 10–{10+r.policy.invulnerableSeconds}{t(" s"," с")}</small>}
          {r.policy?.movementYards&&<small>{t("Movement at 10 s","Движение на 10-й секунде")} · {r.policy.movementYards}{t(" yd away and back"," ярд. от цели и обратно")}</small>}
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
            :i>0&&differentConditions(reference,r)?
              <strong data-combat-different>{t("Market or combat settings may differ. The DPS difference may have several causes.",
                "Рынок или условия боя могут отличаться. У разницы в DPS может быть несколько причин.")}</strong>:null}
          <div>{t("Equipped","Надето")} · {format(r.baseline)} DPS {r.se!==undefined&&"± "+format(r.se)+" SE"}
            {same&&i>0&&" · Δ "+delta(r.baseline,reference.baseline)}</div>
          <div>{t("Recommended","Рекомендация")} · {format(r.dps)} DPS {same&&i>0&&" · Δ "+delta(r.dps,reference.dps)}</div>
          <div>{t("Gear gain","Прирост от вещей")} · {format(gain,true)} DPS {r.gainSE!==undefined&&"± "+format(r.gainSE)+" SE"}
            {r.margin!==undefined&&"± "+format(r.margin)+(r.confidence?" ("+r.confidence+"%)":"")}
            {r.cost>0&&" · "+format(gain*10000/r.cost)+" DPS / "+t("gold","зол.")}</div>
          <small>{r.changes.map(swapLabel).join(" · ")||t("No swaps","Без замен")}</small>
          {same&&i>0&&<small>{t("Change in gear gain","Разница в приросте")} · {format(gain-reference.dps+reference.baseline,true)} DPS
            {" · "+t("Different swaps","Различия в заменах")+" · "+(rotationDifferences(reference.changes,r.changes,swapLabel,t("different variant","другой вариант")).join(" · ")||"—")}</small>}
          {i>0&&same&&reference.jobId&&r.jobId&&(reference.jobId!==r.jobId||reference.goal!==r.goal)&&(reference.replay||r.replay)&&
            <AtlasButton disabled={pending} size="sm" onClick={()=>void measure(reference,r)}>
              {pending?t("Simulating…","Идёт расчёт…"):reference.jobId===r.jobId?t("Test both sets","Проверить оба комплекта"):t("Test both sets with both rotations","Проверить оба комплекта с обеими ротациями")}
            </AtlasButton>}
          {cross&&cross.a===reference&&cross.b===r&&<div role="status" className={styles.stack} data-cross-result>
            {cross.result?<><strong>{t("Sets","Комплекты")} 1 → {i+1} · {cross.result.iterations} {t("fights per set","боёв на комплект")}</strong>
              {cross.result.rows.slice(0,reference.jobId===r.jobId?1:2).map((row,index)=>{
                const uncertainty=replayUncertainty(row);
                return <div key={index}>
                {index?i+1:1}. {index?r.name:reference.name} · {format(row.dps[0])}{row.errors&&" ± "+format(row.errors[0])+" SE"}
                {" → "}{format(row.dps[1])}{row.errors&&" ± "+format(row.errors[1])+" SE"} DPS
                {" · Δ "+delta(row.dps[1],row.dps[0])}{row.se!==undefined&&" ± "+format(row.se)+" DPS SE"}
                {uncertainty?<div data-replay-margin>
                  <small>{uncertainty.paired?t("Approx. 95% margin","Погрешность при ≈95%"):
                    t("Conservative 95% margin (unknown correlation)","Оценка погрешности при ≈95% с запасом (корреляция неизвестна)")}
                    {" ± "+format(uncertainty.margin)+" DPS"}</small>
                  {uncertainty.uncertain&&<div data-replay-uncertain>{t("The difference is within the margin of error.","Разница в пределах погрешности.")}</div>}
                </div>:<div data-replay-unknown>{t("No error estimate for this difference.","Погрешность разницы неизвестна.")}</div>}
              </div>})}
              <small>{reference.jobId===r.jobId?t("Both sets use the same rotation and encounter.","Оба комплекта проверены с одной ротацией и в одинаковых условиях."):t("Each row uses its own rotation and encounter. These new estimates can differ from the search.",
                "Каждая строка использует свою ротацию и условия боя. Новые оценки могут отличаться от результатов поиска.")}</small>
            </>:t("Could not replay these searches. Retry after the active search finishes or run both searches again.",
              "Не удалось повторить расчёты. Дождитесь окончания поиска или заново подберите оба комплекта.")}
          </div>}
        </section>;
      })}
      {!!rows.length&&<small>{t("SE is the standard error. Gear margins apply within a run. Differences between runs are estimates with no significance test.",
        "SE означает стандартную ошибку. Погрешность прироста относится к одному расчёту. Статистическая значимость различий между расчётами не проверялась.")}</small>}
    </div>
  </details>;
}
