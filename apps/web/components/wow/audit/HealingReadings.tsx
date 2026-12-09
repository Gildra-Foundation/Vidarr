import {healingDecision} from "@/lib/wow/gearFarm/healingComparison";
import type {MasteryKey} from "@/lib/wow/gearFarm/healingMastery";
import type {modelChange} from "@/lib/wow/gearFarm/roleModel";

const cases:Record<MasteryKey,[string,string]>={
  halfLight:["Половина бонуса за близость","Half proximity bonus"],
  fullLight:["Полный бонус за близость","Full proximity bonus"],
  firstHot:["Один эффект на цели","First active HoT only"],
  allHots:["Полный бонус за каждый эффект","Full bonus per active HoT"],
  grace:["Искупление вины","Atonement active"],
  deep:["Глубокое исцеление","Deep Healing"],
  gust:["Туманный поток","Gust of Mists"],
  halfLife:["Здоровье лекаря 50%","Healer at 50% health"],
  fullLife:["Здоровье лекаря 100%","Healer at full health"],
};

export function HealingReadings({model,mastery,ru}:{model:ReturnType<typeof modelChange>;mastery:number;ru:boolean}) {
  const {baseline:status,echo,checks}=healingDecision(model,mastery);
  const trials=model?.trials;
  if(!trials?.length||status==="unknown")return <small data-healing-warning>{ru?"Недостаточно данных для маршрута":"Insufficient data for a route"}</small>;
  const holy=trials[0].base.holyTalents;
  const reasons=ru?{single:"Слабее лечение одной цели",party:"Слабее лечение группы",both:"Слабее лечение в обоих сценариях",flat:"Нет прироста эффективного лечения"}:
    {single:"Less single-target healing",party:"Less party healing",both:"Less healing in both scenarios",flat:"No effective healing gain"};
  const echoTrials=echo&&echo!=="unknown"?model?.echo?.trials:undefined;
  const loss=checks?.find(c=>c.status!=="gain")?.status;
  const n=new Intl.NumberFormat(ru?"ru":"en",{maximumFractionDigits:0});
  return <>
    {status!=="gain"&&<strong data-healing-warning>{reasons[status]} · {ru?"Вне маршрута":"Off route"}</strong>}
    {(echo==="unknown"||checks?.length===0)&&<strong data-healing-warning>{ru?"Нет данных об искусности · Вне маршрута":"Mastery data unavailable · Off route"}</strong>}
    {echo&&echo!=="unknown"&&echo!=="gain"&&status==="gain"&&<strong data-healing-warning data-echo-loss>
      {ru?"С «Эхом Света»":"With Echo of Light"} · {reasons[echo]} · {ru?"Вне маршрута":"Off route"}
    </strong>}
    {status==="gain"&&loss&&loss!=="unknown"&&loss!=="gain"&&<strong data-healing-warning data-mastery-loss>
      {ru?"С искусностью":"With mastery"} · {reasons[loss]} · {ru?"Вне маршрута":"Off route"}
    </strong>}
    <details>
    <summary>{ru?"Лечение одной цели и группы":"Single-target and party healing"}</summary>
    {trials.map(({base,swap})=>{
      const extra=echoTrials?.find(t=>t.base.targets===base.targets);
      const pair=(key:"hps"|"overheal"|"mana"|"absorbed"|"periodic")=>n.format(base[key])+" → "+n.format(swap[key]);
      return <div key={base.targets}>
        <strong>{base.targets===1?(ru?"Одна цель":"One target"):(ru?"Группа из пяти":"Party of five")} · {base.seconds} {ru?"с":"s"}</strong>
        <div>{ru?"Лечение и поглощение/с":"Healing and absorbs/s"} {pair("hps")}</div>
        {extra&&<div data-echo-hps>{ru?"С «Эхом Света»":"With Echo of Light"} · {n.format(extra.base.hps)} → {n.format(extra.swap.hps)} HPS</div>}
        {checks?.map(({key},i)=>{
          const run=model?.sensitivity?.runs[i]?.find(t=>t.base.targets===base.targets);
          return run&&<div data-mastery-case={key} key={key}>{cases[key][ru?0:1]} · {n.format(run.base.hps)} → {n.format(run.swap.hps)} HPS</div>;
        })}
        <small>{ru?"Избыточное лечение":"Overhealing"} {pair("overheal")} · {ru?"Мана":"Mana"} {pair("mana")}%</small>
        {holy?.includes(2050)&&<div>{ru?"Безмятежность":"Serenity"} × {n.format(base.casts[2050]??0)} → {n.format(swap.casts[2050]??0)}</div>}
        {base.targets===5&&holy?.includes(596)&&<div>{ru?"Молитва исцеления":"Prayer of Healing"} × {n.format(base.casts[596]??0)} → {n.format(swap.casts[596]??0)}</div>}
        {!!(base.splash||swap.splash)&&<small>{ru?"Безмятежность на союзников":"Serenity healing on other allies"} {n.format(base.splash??0)} → {n.format(swap.splash??0)}</small>}
        {!!(base.periodic||swap.periodic)&&<div>{ru?"Периодическое лечение":"Healing over time"} {pair("periodic")}</div>}
        {!!(base.absorbed||swap.absorbed)&&<div>{ru?"Поглощено":"Absorbed"} {pair("absorbed")}</div>}
      </div>;
    })}
    <small>{ru?"Учебный сценарий с уроном раз в 2 с и восстановлением 0,5% базовой маны в секунду. ":
      "Test scenario with damage every 2 s and 0.5% base mana regenerated per second. "}
      {checks?.length?(ru?"Искусность проверена отдельно. Таланты и эффекты предметов учтены не полностью.":
        "Mastery is tested separately. Talent and item effects are incomplete."):
      echoTrials?(ru?"Учтена часть выбранных талантов. Искусность проверена отдельно, без задержки срабатывания. Эффекты предметов не учтены.":
        "Includes some selected talents. Mastery is tested separately with no proc delay. Excludes item effects."):
      holy?.length?(ru?"Учтена часть выбранных талантов. Без искусности и эффектов предметов.":"Includes some selected talents. Excludes mastery and item effects."):
        (ru?"Без талантов, искусности и эффектов предметов.":"Excludes talents, mastery and item effects.")}</small>
    {checks?.some(c=>c.key==="firstHot")&&<small> {ru?"Для нескольких эффектов показаны две оценки. Точная величина снижения бонуса неизвестна.":
      "Two estimates cover overlapping HoTs. The exact reduction is unknown."}</small>}
    {checks?.some(c=>c.key==="deep"||c.key==="fullLife")&&<small> {ru?"Запас здоровья каждой цели принят равным запасу лекаря.":
      "Each target uses the healer’s maximum health."}</small>}
  </details></>;
}
