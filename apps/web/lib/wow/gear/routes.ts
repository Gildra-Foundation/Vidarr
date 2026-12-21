export type Visit={id:string;seconds:number;drops:number[];tracked?:number[]};
export type Destination={id:string;name:string;items:{id:number;name:string}[]};

export function observedRoute(destinations:Destination[],log:Visit[]) {
  if(log.some(r=>!Number.isSafeInteger(r.seconds)||r.seconds<=0||r.seconds>86400||
    !Array.isArray(r.drops)||r.drops.some(n=>!Number.isSafeInteger(n)||n<=0)))throw new Error("invalid_run");
  return destinations.map((destination,index)=>{
    const targets=new Set(destination.items.map(item=>item.id));
    const visits=log.filter(r=>r.id===destination.id&&(!r.tracked||[...targets].every(id=>r.tracked!.includes(id))));
    const runs=visits.length;
    const successes=visits.filter(r=>r.drops.some(id=>targets.has(id))).length;
    const seconds=visits.reduce((n,r)=>n+r.seconds,0);
    // One success per visit, including when several useful items drop together.
    // Log time per success is empirical. No assumed independent boss chances.
    return {...destination,index,runs,successes,rate:runs?successes/runs:null,
      average:runs?seconds/runs:null,timePerSuccess:successes?seconds/successes:null};
  }).sort((a,b)=>a.timePerSuccess===null||b.timePerSuccess===null?
    Number(a.timePerSuccess===null)-Number(b.timePerSuccess===null)||a.index-b.index:
    a.timePerSuccess-b.timePerSuccess||a.index-b.index);
}
