import type {TankTrial} from "@/lib/wow/gearFarm/tank";

export function TankReadings({trials,ru}:{trials?:TankTrial[];ru:boolean}) {
  if(!trials?.length)return <small>{ru?"SimC не подтвердил данные о входящем уроне":"Incoming damage unavailable in SimC"}</small>;
  const number=new Intl.NumberFormat(ru?"ru":"en",{maximumFractionDigits:0});
  return <details>
    <summary>{ru?"Урон по танку":"Damage taken"} · SimC · {trials.length}/2</summary>
    <small>{ru?"120 с, одна цель. Средние значения с защитными способностями. Малые различия могут быть случайными.":
      "120 s, one target. Means with defensive abilities. Small differences may be random."}</small>
    {trials.map(({before,after,engine})=>{
      const pair=(field:"dtps"|"healing"|"absorption"|"deaths")=>number.format(before[field])+" → "+number.format(after[field]);
      return <div key={before.profile}>
        <strong>{before.profile==="melee"?(ru?"Ближний бой":"Melee"):(ru?"Магия огня":"Fire magic")}</strong>
        <div>{ru?"Урон/с":"Damage/s"} {pair("dtps")} · {ru?"Лечение/с":"Healing/s"} {pair("healing")} · {ru?"Поглощение/с":"Absorbs/s"} {pair("absorption")}</div>
        <small>{ru?"Смерти":"Deaths"} {pair("deaths")} / {before.samples} · {engine}</small>
      </div>;
    })}
  </details>;
}
