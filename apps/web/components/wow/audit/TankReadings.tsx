import {compareTankDamage,tankProfiles} from "@/lib/wow/gearFarm/tankComparison";
import type {TankTrial} from "@/lib/wow/gearFarm/tank";

export function TankReadings({trials,ru}:{trials?:TankTrial[];ru:boolean}) {
  if(!trials?.length)return <small>{ru?"SimC не подтвердил данные о входящем уроне":"Incoming damage unavailable in SimC"}</small>;
  const number=new Intl.NumberFormat(ru?"ru":"en",{maximumFractionDigits:0});
  const diff=new Intl.NumberFormat(ru?"ru":"en",{maximumFractionDigits:1,signDisplay:"exceptZero"});
  const labels=ru?{lower:"Урона меньше",higher:"Урона больше",uncertain:"В пределах погрешности",deaths:"Были смерти, сравнение ненадёжно"}:
    {lower:"Less damage taken",higher:"More damage taken",uncertain:"Within margin of error",deaths:"Deaths occurred, comparison unreliable"};
  const worse=trials.filter(t=>compareTankDamage(t).kind==="higher");
  const deaths=trials.some(t=>compareTankDamage(t).kind==="deaths");
  const label=(profile:string)=>profile==="mixed"?(ru?"Ближний бой и магия":"Melee and magic"):profile==="melee"?(ru?"Ближний бой":"Melee"):(ru?"Магия огня":"Fire magic");
  return <details>
    <summary>{ru?"Урон по танку":"Damage taken"} · SimC · {trials.length}/{tankProfiles.length}
      {deaths&&<span> · {labels.deaths}</span>}
      {worse.length>0&&<span data-tank-warning> · {labels.higher} ({worse.map(t=>label(t.before.profile)).join(", ")})</span>}
    </summary>
    <small>{ru?"120 с, одна цель. Средние значения с защитными способностями. Погрешность приблизительная.":
      "120 s, one target. Means with defensive abilities. Margins are approximate."}</small>
    {trials.map(({before,after,engine})=>{
      const change=compareTankDamage({before,after,engine});
      const pair=(field:"dtps"|"healing"|"absorption"|"deaths")=>number.format(before[field])+" → "+number.format(after[field]);
      return <div key={before.profile}>
        <strong>{label(before.profile)}</strong>
        {change.kind!=="unknown"&&<div>{labels[change.kind]}
          {change.kind!=="deaths"&&<> · {diff.format(change.delta)} ± {number.format(Math.ceil(change.margin))} {ru?"урона/с":"damage/s"}</>}
        </div>}
        <div>{ru?"Урон/с":"Damage/s"} {pair("dtps")} · {ru?"Лечение/с":"Healing/s"} {pair("healing")} · {ru?"Поглощение/с":"Absorbs/s"} {pair("absorption")}</div>
        <small>{ru?"Смерти":"Deaths"} {pair("deaths")} / {before.samples} · {engine}</small>
      </div>;
    })}
  </details>;
}
