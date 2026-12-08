import {healingComparison} from "@/lib/wow/gearFarm/healingComparison";
import type {modelChange} from "@/lib/wow/gearFarm/roleModel";

export function HealingReadings({trials,ru}:{trials:NonNullable<ReturnType<typeof modelChange>>["trials"];ru:boolean}) {
  const status=healingComparison(trials);
  if(!trials?.length||status==="unknown")return <small data-healing-warning>{ru?"Недостаточно данных для маршрута":"Insufficient data for a route"}</small>;
  const reasons=ru?{single:"Слабее лечение одной цели",party:"Слабее лечение группы",both:"Слабее лечение в обоих сценариях",flat:"Нет прироста эффективного лечения"}:
    {single:"Less single-target healing",party:"Less party healing",both:"Less healing in both scenarios",flat:"No effective healing gain"};
  const n=new Intl.NumberFormat(ru?"ru":"en",{maximumFractionDigits:0});
  return <>
    {status!=="gain"&&<strong data-healing-warning>{reasons[status]} · {ru?"Вне маршрута":"Off route"}</strong>}
    <details>
    <summary>{ru?"Лечение одной цели и группы":"Single-target and party healing"}</summary>
    {trials.map(({base,swap})=>{
      const pair=(key:"hps"|"overheal"|"mana"|"absorbed"|"periodic")=>n.format(base[key])+" → "+n.format(swap[key]);
      return <div key={base.targets}>
        <strong>{base.targets===1?(ru?"Одна цель":"One target"):(ru?"Группа из пяти":"Party of five")} · {base.seconds} {ru?"с":"s"}</strong>
        <div>{ru?"Лечение и поглощение/с":"Healing and absorbs/s"} {pair("hps")}</div>
        <small>{ru?"Избыточное лечение":"Overhealing"} {pair("overheal")} · {ru?"Мана":"Mana"} {pair("mana")}%</small>
        {!!(base.periodic||swap.periodic)&&<div>{ru?"Периодическое лечение":"Healing over time"} {pair("periodic")}</div>}
        {!!(base.absorbed||swap.absorbed)&&<div>{ru?"Поглощено":"Absorbed"} {pair("absorbed")}</div>}
      </div>;
    })}
    <small>{ru?"Учебный сценарий с уроном раз в 2 с и восстановлением 0,5% базовой маны в секунду. Без талантов, искусности и эффектов предметов.":
      "Test scenario with damage every 2 s and 0.5% base mana regenerated per second. Excludes talents, mastery and item effects."}</small>
  </details></>;
}
