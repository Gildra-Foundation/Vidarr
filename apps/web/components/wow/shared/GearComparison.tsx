import {differences,type Snapshot} from "@/lib/wow/gear/comparison";

export function GearComparison({left,right,ru}:{left:{label:string;snapshot:Snapshot};right:{label:string;snapshot:Snapshot};ru:boolean}) {
  const a=left.snapshot,b=right.snapshot,diff=differences(a,b);
  const number=(n:number)=>n.toLocaleString(ru?"ru":"en",{maximumFractionDigits:4});
  const gold=(n:number)=>number(n/10000)+(ru?" зол.":" g");
  return <section data-gear-comparison aria-label={ru?"Сравнение":"Comparison"} style={{overflowWrap:"anywhere",minWidth:0}}>
    <h3>{left.label} → {right.label}</h3>
    <p>{gold(a.cost)} → {gold(b.cost)} · Δ {gold(diff.cost)}</p>
    <p>{diff.dps===null?(ru?"Разные профили, симуляторы или условия боя. Сравнение DPS недоступно.":"Profiles, engines or fights differ. DPS cannot be compared."):
      <>{number(a.dps)} → {number(b.dps)} DPS · Δ {number(diff.dps)}</>}</p>
    {diff.slots.map(({slot,left:l,right:r})=><div key={slot}><b>{slot}</b>
      {[l,r].map((x,i)=><div key={i}>{i?"→ ":""}{x?<>{x.name} · {x.source}{x.price!==undefined && " · "+gold(x.price)}</>:
        ru?"Без замены":"Unchanged"}</div>)}</div>)}
    {!diff.slots.length && <p>{ru?"Одинаковые замены":"Same replacements"}</p>}
    <small>{ru?"Снимки на момент расчёта":"Snapshots at calculation time"} · {[a,b].map(x=>new Date(x.asOf).toLocaleString(ru?"ru":"en")).join(" / ")}</small>
  </section>;
}
