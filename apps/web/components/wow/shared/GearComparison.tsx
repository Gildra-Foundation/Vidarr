import {foreverSlots,foreverWireSlots} from "@/lib/wow/gear/slots";
import {upgradeSlotName} from "../audit/characterUpgradesCopy";
import {comparisonCopy} from "@/lib/wow/gear/comparisonCopy";
import {differences,type Snapshot} from "@/lib/wow/gear/comparison";

export function GearComparison({left,right,ru}:{left:{label:string;snapshot:Snapshot};right:{label:string;snapshot:Snapshot};ru:boolean}) {
  const a=left.snapshot,b=right.snapshot,diff=differences(a,b);
  const slotLabel=(slot:string)=>{
    const key=a.edition==="forever"?foreverSlots[foreverWireSlots.findIndex(name=>name===slot)]??slot:slot;
    return key==="RANGED"?comparisonCopy[ru?"ru":"en"].ranged:upgradeSlotName(key,ru);
  };
  const number=(n:number)=>n.toLocaleString(ru?"ru":"en",{maximumFractionDigits:4});
  const gold=(n:number)=>number(n/10000)+(comparisonCopy[ru?"ru":"en"].gold);
  return <section data-gear-comparison aria-label={comparisonCopy[ru?"ru":"en"].comparison} style={{overflowWrap:"anywhere",minWidth:0}}>
    <h3>{left.label} → {right.label}</h3>
    <p>{gold(a.cost)} → {gold(b.cost)} · Δ {gold(diff.cost)}</p>
    <p>{diff.dps===null?(comparisonCopy[ru?"ru":"en"].different):
      <>{number(a.dps)} → {number(b.dps)} DPS · Δ {number(diff.dps)}</>}</p>
    {diff.slots.map(({slot,left:l,right:r})=><div key={slot}><b>{slotLabel(slot)}</b>
      {[l,r].map((x,i)=><div key={i}>{i?"→ ":""}{x?<>{x.name} · {x.source}{x.price!==undefined && " · "+gold(x.price)}</>:
        comparisonCopy[ru?"ru":"en"].unchanged}</div>)}</div>)}
    {!diff.slots.length && <p>{comparisonCopy[ru?"ru":"en"].same}</p>}
    <small>{comparisonCopy[ru?"ru":"en"].asOf} · {[a,b].map(x=>new Date(x.asOf).toLocaleString(ru?"ru":"en")).join(" / ")}</small>
  </section>;
}
