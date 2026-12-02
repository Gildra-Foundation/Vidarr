"use client";
import { useEffect, useState, type FormEvent } from "react";
import { AtlasField, AtlasInput, AtlasSelect } from "@gildra/atlas-ui/AtlasField";
import { AtlasButton } from "@gildra/atlas-ui/AtlasButton";
import { AtlasSection } from "@gildra/atlas-ui/AtlasSection";
import { AuctionProgress } from "@/components/wow/audit/AuctionProgress";
import type { Lang } from "@/lib/i18n-paths";
import styles from "./foreverPicker.module.css";

const endpoint = "/api/wow/forever/auction";
const key = "forever-auction-search";
const names: Record<string, [string,string]> = {
  "druid-balance":["Balance druid","Друид, баланс"], "hunter-marksmanship":["Marksmanship hunter","Охотник, стрельба"],
  "mage-fire":["Fire mage","Маг, огонь"], "paladin-retribution":["Retribution paladin","Паладин, воздаяние"],
  "priest-shadow":["Shadow priest","Жрец, тьма"], "rogue-combat":["Combat rogue","Разбойник, бой"],
  "shaman-elemental":["Elemental shaman","Шаман, стихии"], "warlock-destruction":["Destruction warlock","Чернокнижник, разрушение"],
  "warrior-fury":["Fury warrior","Воин, неистовство"],
};
const rawStatRu: Record<string,string> = {
  Strength:"Сила",Agility:"Ловкость",Stamina:"Выносливость",Intellect:"Интеллект",HealingPower:"Сила исцеления",
  SpellDamage:"Урон заклинаний",ArcaneDamage:"Урон тайной магией",FireDamage:"Урон от огня",FrostDamage:"Урон от льда",
  HolyDamage:"Урон от светлой магии",NatureDamage:"Урон от сил природы",ShadowDamage:"Урон от тёмной магии",
  SpellPiercing:"Проникающая способность заклинаний",Spirit:"Дух",AttackPower:"Сила атаки",RangedAttackPower:"Сила атаки дальнего боя",
  FeralAttackPower:"Сила атаки в зверином облике",HitRating:"Рейтинг меткости",CritRating:"Рейтинг критического удара",
  HasteRating:"Рейтинг скорости",ArmorPenetration:"Пробивание брони",ExpertiseRating:"Рейтинг мастерства",DefenseRating:"Рейтинг защиты",
  BlockRating:"Рейтинг блока",BlockValue:"Величина блока",DodgeRating:"Рейтинг уклонения",ParryRating:"Рейтинг парирования",
  Armor:"Броня",BonusArmor:"Дополнительная броня",Health:"Здоровье",Mana:"Мана",MP5:"Мана за 5 секунд",
  ArcaneResistance:"Сопротивление тайной магии",FireResistance:"Сопротивление огню",FrostResistance:"Сопротивление льду",
  NatureResistance:"Сопротивление силам природы",ShadowResistance:"Сопротивление тёмной магии",PhysicalDamage:"Физический урон",
  ArmorNoMods:"Броня без модификаторов",
};
function statName(field:string,ru:boolean) {
  if(field==="MainHand") return ru?"DPS оружия в правой руке":"Main-hand weapon DPS";
  if(field==="OffHand") return ru?"DPS оружия в левой руке":"Off-hand weapon DPS";
  if(field==="Ranged") return ru?"DPS оружия дальнего боя":"Ranged weapon DPS";
  const name=field.replace(/^Stat/,"");
  return ru && rawStatRu[name] ? rawStatRu[name] : name.replace(/([a-z])([A-Z])/g,"$1 $2");
}

const slots = ["Head","Neck","Shoulder","Back","Chest","Wrist","Hands","Waist","Legs","Feet","Finger1","Finger2","Trinket1","Trinket2","MainHand","OffHand","Ranged"];
const slotRu = ["Голова","Шея","Плечи","Спина","Грудь","Запястья","Кисти рук","Пояс","Ноги","Ступни","Кольцо 1","Кольцо 2","Аксессуар 1","Аксессуар 2","Правая рука","Левая рука","Дальний бой"];
type Options = { houses: {id:number; faction:number; name:string}[]; profiles: {id:string; faction:number}[]; latest?: string };
type Winner = { dps:number; gain:number; gainPerGold:number|null; gainStandardError:number; copper:number;
  purchases:{name:string;id:number;quantity:number;copper:number}[]; changes:{slot:string;name:string|null}[] };
type Weight = {stat:string;step:number;dpsPerUnit:number;standardError:number};
type Job = { id:string; state:string; stage?:string; reason?:string; ahead:number; mode?:string; bestDps?:Winner|null; bestValue?:Winner|null;
  marketUpdated?:string; scored?:number; visited?:number; previewCount?:number; domainSize?:string; domainExhausted?:boolean;
  weights?:Weight[]; weaponWeights?:Weight[]; weightsDone?:number; weightsTotal?:number; marketCounts?:Record<string,number>; house?:number; budgetCopper?:number };
const active = (j: Job|null) => j?.state === "running" || j?.state === "queued";

async function api<T>(url: string, method = "GET", data?: unknown): Promise<T> {
  const res = await fetch(url, { method, cache:"no-store", ...(data === undefined ? {} : {
    headers:{"Content-Type":"application/json"}, body:JSON.stringify(data) }) });
  const result = await res.json();
  if (!res.ok) throw new Error(result.error ?? String(res.status));
  return result;
}

function Recommendation({ row, value, lang, finished }: { row?:Winner|null; value?:boolean; lang:Lang; finished:boolean }) {
  const ru=lang==="ru";
  const fmt=(n:number,d=2)=>n.toLocaleString(lang,{maximumFractionDigits:d});
  const gold=(n:number)=>fmt(n/10000,4)+(ru?" зол.":" gold");
  return <article className={styles.result}>
    <h3>{value ? (ru?"Лучший прирост за золото":"Best gain per gold") : (ru?"Максимум DPS":"Highest DPS")}</h3>
    {!row ? <p>{finished && value ? (ru?"Среди проверенных покупок прироста DPS нет.":"No tested purchase increased DPS.") :
      ru?"Ожидаем проверенную сборку.":"Waiting for a verified loadout."}</p> : <>
      <strong>{value ? fmt(row.gainPerGold ?? 0,4)+(ru?" DPS/зол.":" DPS/gold") : fmt(row.dps)+" DPS"}</strong>
      <p>{row.gain>=0?"+":""}{fmt(row.gain)} DPS {row.gainStandardError>0 && <span title={ru?"Стандартная ошибка прироста DPS":"Standard error of the DPS gain"}>± {fmt(row.gainStandardError)}</span>} · {gold(row.copper)}</p>
      {row.changes.length ? <ul>{row.changes.map(c=><li key={c.slot}>{ru?slotRu[slots.indexOf(c.slot)]??c.slot:c.slot.replace(/([a-z])([A-Z0-9])/g,"$1 $2")} — {c.name??(ru?"снять":"unequip")}</li>)}</ul> :
        <p>{ru?"Текущая экипировка":"Currently equipped gear"}</p>}
      {!!row.purchases.length && <details><summary>{ru?"Лоты для покупки":"Buyout listings"}</summary><ul>{row.purchases.map(p=>
        <li key={p.id}>{p.name} ×{p.quantity} · {gold(p.copper)} · #{p.id}</li>)}</ul></details>}
    </>}
  </article>;
}

export function ForeverPicker({lang}:{lang:Lang}) {
  const ru=lang==="ru";
  const t=(en:string,ruText:string)=>ru?ruText:en;
  const [options,setOptions]=useState<Options|null>(null);
  const [demo,setDemo]=useState("warrior-fury"), [house,setHouse]=useState(0), [budget,setBudget]=useState("10000");
  const [file,setFile]=useState<File|null>(null), [scope,setScope]=useState("all"), [mode,setMode]=useState("quick");
  const [job,setJob]=useState<Job|null>(null), [jobId,setJobId]=useState(""), [busy,setBusy]=useState(false);
  const [error,setError]=useState(""), [reload,setReload]=useState(0);
  const faction=options?.profiles.find(x=>x.id===demo)?.faction;
  useEffect(()=>{
    let live=true;
    api<Options>(endpoint).then(o=>{
      if(!live) return;
      setOptions(o);
      const old=o.latest||localStorage.getItem(key);
      if(old) setJobId(old);
    }).catch(e=>{if(live) setError(e.message)});
    return ()=>{live=false};
  },[reload]);
  useEffect(()=>{
    if(!options) return;
    const valid=options.houses.filter(h=>!faction||h.faction===faction||h.faction===3);
    setHouse(prev=>valid.some(h=>h.id===prev)?prev:(valid.find(h=>h.id===(faction===2?113:111))??valid[0])?.id??0);
  },[options,faction]);
  useEffect(()=>{
    if(!jobId) return;
    let live=true, timer:ReturnType<typeof setTimeout>;
    async function read() {
      try {
        const j=await api<Job>(endpoint+"?id="+jobId);
        if(!live) return;
        setJob(j); setError("");
        if(active(j)) timer=setTimeout(read,1500);
      } catch(e) {
        if(!live) return;
        const message=(e as Error).message;
        if(message==="Search not found" || message.includes("browser session")) {
          localStorage.removeItem(key); setJobId(""); setJob(null);
        } else { setError(message); timer=setTimeout(read,4000); }
      }
    }
    void read();
    return ()=>{live=false;clearTimeout(timer)};
  },[jobId]);
  async function submit(event:FormEvent) {
    event.preventDefault(); setBusy(true); setError("");
    try {
      if(!demo && (!file||file.size>250*1024)) throw new Error(t("Select a WoWSims JSON up to 250 KiB.","Выберите JSON WoWSims до 250 КиБ."));
      const profile=demo?undefined:JSON.parse(await file!.text());
      const selected=scope==="all"?undefined:scope==="rings"?[10,11]:scope==="weapons"?[14,15]:[Number(scope)];
      const j=await api<Job>(endpoint,"POST",{house,budgetGold:Number(budget),mode,slots:selected,...(demo?{demo}:{profile})});
      setJob(j); setJobId(j.id); localStorage.setItem(key,j.id);
    } catch(e) {setError((e as Error).message)} finally {setBusy(false)}
  }
  async function cancel() {
    setBusy(true);
    try { setJob(await api<Job>(endpoint+"?id="+jobId,"DELETE")); }
    catch(e) {setError((e as Error).message)} finally {setBusy(false)}
  }
  const stage=job?.state==="queued"?t("Queued","В очереди")+(job.ahead?" · "+job.ahead+" "+t("ahead","впереди"):""):
    job?.stage==="market"?t("Loading buyouts","Загружаем цены выкупа"):job?.stage==="weights"?t("Measuring stat weights","Измеряем веса характеристик"):
    job?.stage==="weaponWeights"?t("Measuring weapon DPS by hand","Проверяем вес урона оружия по рукам"):
    job?.stage==="simulate"?t("Simulating affordable loadouts","Проверяем сборки в бюджете"):t("Checking the character","Проверяем персонажа");
  const total=job?.mode==="quick"?job.previewCount:Number(job?.domainSize);
  const progress=job?.stage==="weights"&&job.weightsTotal?{completed:job.weightsDone??0,total:job.weightsTotal}:
    job?.stage==="simulate"&&total&&Number.isSafeInteger(total)?{completed:job.visited??0,total}:null;
  const unresolved=Object.entries(job?.marketCounts??{}).filter(([k])=>k.startsWith("unresolved")).reduce((n,[,v])=>n+v,0);
  const pending=active(job);
  const measured=[...(job?.weights??[]),...(job?.weaponWeights??[])];
  return <div className={styles.body}>
    <AtlasSection id="auction-search" title={t("Character and auction","Персонаж и аукцион")}>
      <form className={styles.form} onSubmit={submit}>
        <AtlasField htmlFor="fa-profile" label={t("Character","Персонаж")}>
          <AtlasSelect id="fa-profile" value={demo} onChange={e=>setDemo(e.target.value)}>
            <option value="">{t("Import my WoWSims JSON","Загрузить свой JSON WoWSims")}</option>
            {(options?.profiles??[]).map(x=><option key={x.id} value={x.id}>{t("Example","Пример")} · {names[x.id]?.[ru?1:0]??x.id}</option>)}
          </AtlasSelect>
        </AtlasField>
        {!demo && <AtlasField htmlFor="fa-file" label={t("WoWSims JSON","Файл WoWSims")} hint={t("Include equipment, an explicit APL rotation and encounter settings.","Включите экипировку, ротацию с явным списком действий APL и настройки боя.")}>
          <input required id="fa-file" type="file" accept=".json,application/json" onChange={e=>setFile(e.target.files?.[0]??null)} />
        </AtlasField>}
        <AtlasField htmlFor="fa-market" label={t("EU · Normal auction house","Аукцион EU · обычные миры")}>
          <AtlasSelect id="fa-market" value={house} onChange={e=>setHouse(Number(e.target.value))}>
            {!options && <option value={0}>{t("Loading markets…","Загружаем аукционы…")}</option>}
            {options?.houses.filter(h=>!faction||h.faction===faction||h.faction===3).map(h=><option key={h.id} value={h.id}>
              {ru?["","Альянс","Орда","Нейтральный"][h.faction]:h.name} · {h.id}
            </option>)}
          </AtlasSelect>
        </AtlasField>
        <AtlasField htmlFor="fa-budget" label={t("Total budget in gold","Общий бюджет в золоте")}>
          <AtlasInput id="fa-budget" type="number" min={0} max={10000000} step={1} required value={budget} onChange={e=>setBudget(e.target.value)} />
        </AtlasField>
        <AtlasField htmlFor="fa-slots" label={t("Equipment slots","Слоты экипировки")}>
          <AtlasSelect id="fa-slots" value={scope} onChange={e=>setScope(e.target.value)}>
            <option value="all">{t("All slots","Все слоты")}</option><option value="rings">{t("Both rings","Оба кольца")}</option>
            <option value="weapons">{t("Both hands","Обе руки")}</option>
            {slots.map((s,i)=><option key={s} value={i}>{ru?slotRu[i]:s}</option>)}
          </AtlasSelect>
        </AtlasField>
        <AtlasField htmlFor="fa-mode" label={t("Search","Режим")} hint={mode==="quick"?t("Simulates up to 72 promising loadouts.","Проверяет в бою до 72 перспективных сборок."):
          t("Checks every affordable combination of recognized listings. This can take hours. Results appear during the search.","Проверяет все доступные сочетания распознанных лотов в бюджете. Поиск может занять часы. Найденные сборки появляются по ходу расчёта.")}>
          <AtlasSelect id="fa-mode" value={mode} onChange={e=>setMode(e.target.value)}>
            <option value="quick">{t("Quick","Быстрый")}</option><option value="full">{t("Full","Полный")}</option>
          </AtlasSelect>
        </AtlasField>
        <div className={styles.action}><AtlasButton type="submit" variant="primary" disabled={!options||!house||busy||pending}>{t("Find gear","Подобрать экипировку")}</AtlasButton></div>
      </form>
      {error && <p role="alert">{error} {!options && <AtlasButton variant="ghost" onClick={()=>{setError("");setReload(n=>n+1)}}>{t("Retry","Повторить")}</AtlasButton>}</p>}
    </AtlasSection>
    {job && <AtlasSection id="auction-results" title={pending?t("Best so far","Лучшие на данный момент"):t("Search results","Результаты подбора")}>
      {pending ? <div className={styles.status}><AuctionProgress stageKey={job.stage??job.state} locale={lang} label={stage} counted={progress}/>
        <AtlasButton variant="secondary" disabled={busy} onClick={cancel}>{t("Stop search","Остановить")}</AtlasButton></div> :
        <p role="status">{job.state==="done"?(job.domainExhausted?t("All eligible combinations checked.","Проверены все допустимые сочетания."):
          t("Quick search complete.","Быстрый подбор завершён.")):t("Search incomplete.","Поиск не завершён.")} {job.reason}</p>}
      {job.mode==="full" && job.domainSize && <p>{t("Combinations visited","Просмотрено сочетаний")} · {(job.visited??0).toLocaleString(lang)} / {BigInt(job.domainSize).toLocaleString(lang)}</p>}
      {job.marketUpdated && <p>{t("Prices","Цены")} · EU {job.house} · {new Date(job.marketUpdated).toLocaleString(lang)} · {t("Tested","Проверено сборок")} {job.scored??0}</p>}
      <div className={styles.results}><Recommendation lang={lang} row={job.bestDps} finished={!pending}/><Recommendation lang={lang} row={job.bestValue} finished={!pending} value/></div>
      {!!measured.length && <details className={styles.weights}><summary>{t("Stat weights for this character","Веса характеристик этого персонажа")}</summary>
        <p>{t("DPS gained per point when adding 4 or 14 points to this character. ± shows one standard error across paired fights.",
          "Прирост DPS за единицу при добавлении 4 или 14 очков к текущей сборке. Знак ± показывает стандартную ошибку по парным боям.")}</p>
        <table><thead><tr><th>{t("Stat","Характеристика")}</th><th>+4</th><th>+14</th></tr></thead>
          <tbody>{[...new Set(measured.map(w=>w.stat))].map(stat=><tr key={stat}><th scope="row">{statName(stat,ru)}</th>
            {[4,14].map(step=>{
              const w=measured.find(x=>x.stat===stat && x.step===step);
              return <td key={step}>{w ? <>{w.dpsPerUnit.toLocaleString(lang,{maximumFractionDigits:3})}<small> ± {w.standardError.toLocaleString(lang,{maximumFractionDigits:3})}</small></> : "—"}</td>;
            })}</tr>)}</tbody></table>
      </details>}
      {!!unresolved && <p className={styles.note}>{t("Listings excluded because their exact item variant is unknown","Пропущено лотов, у которых не удалось определить точную версию предмета")} · {unresolved.toLocaleString(lang)}</p>}
    </AtlasSection>}
  </div>;
}
