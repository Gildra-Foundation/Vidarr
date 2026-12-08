import "server-only";
import {createHash} from "node:crypto";
import {farmArchive} from "./archive";
import type {FarmSimulationOption as Option} from "./confirmation";
import type {GearFarmSettings} from "./types";
import type {GearPlanSimulation} from "../auctionGearPlanner";

type Checkpoint = {
  pool: string; cursor: string; seeded: string[]; checked: number;
  finalists: string[][]; until: number;
};
const recent = new Map<string,Checkpoint>();
const digest = (data:unknown) => createHash("sha256").update(JSON.stringify(data)).digest("hex");

// A mixed-radix position encodes one choice per slot, including keeping the worn item.
// Only the cursor, hashes of initial suggestions and a handful of finalists are saved.
export function setScan(options:Option[],settings:GearFarmSettings,baseline:GearPlanSimulation,profile?:string) {
  const {depth,...rules} = settings;
  const scope = digest(["farm-sets-v1",profile,rules,baseline.engine,baseline.iterations]);
  const disk = profile ? farmArchive(scope) : undefined;
  const ids = new Map(options.map(o=>[o,digest([o.activityId,o.target.encounterId,o.candidate.slotType,
    o.candidate.itemId,o.variantKey,o.copy,o.customization,o.target.upgrade,o.target.catalyst?.itemId,o.target.tokenId,
    o.offer?.auctionId,o.offer?.costCopper,o.offer?.quantity])]));
  const byId = new Map(options.map(o=>[ids.get(o)!,o]));
  const keys = [...byId.keys()].sort();
  const pool = digest(keys);
  const old:Checkpoint|undefined = depth && profile ? recent.get(scope) ?? disk?.read() : undefined;
  const live = old && old.until>Date.now() ? old : undefined;
  const same = live?.pool===pool ? live : undefined;
  const key = (rows:Option[]) => rows.map(o=>ids.get(o)!).sort().join(".");
  const previous = (live?.finalists ?? []).flatMap(row=>row.every(id=>byId.has(id)) ? [row.map(id=>byId.get(id)!)] : []);
  const slots = new Map<string,Option[]>();
  for (const id of keys) {
    const option=byId.get(id)!;
    const slot=option.candidate.slotType;
    if (!slots.has(slot)) slots.set(slot,[]);
    slots.get(slot)!.push(option);
  }
  const pools=[...slots.values()];
  const total = settings.vault || pools.length<2 ? 0n : pools.reduce((n,p)=>n*BigInt(p.length+1),1n);
  let cursor = BigInt(same?.cursor ?? "1");
  const seeded = new Set(same?.seeded);
  return {
    key, previous, resumed:!!same,
    seed: (rows:Option[]) => seeded.add(key(rows)),
    get more(){return cursor<total;},
    get checked(){return same?.checked ?? 0;},
    take() {
      const picks:Option[]=[];
      let n=cursor++;
      for (const choices of pools) {
        const base=BigInt(choices.length+1);
        const index=Number(n%base);
        if (index) picks.push(choices[index-1]);
        n/=base;
        if(!n)break;
      }
      return picks.length>1 && !seeded.has(key(picks)) ? picks : undefined;
    },
    rewind(){cursor--;},
    save(checked:number, finalists:Option[][]) {
      if (!profile || settings.vault) return;
      const next:Checkpoint={pool,cursor:String(cursor),checked,seeded:[...seeded],
        finalists:finalists.filter(row=>row.length>1).map(row=>row.map(o=>ids.get(o)!)),
        until:Date.now()+86400000};
      const current=recent.get(scope);
      if (current && current.until>Date.now() && current.pool===pool && BigInt(current.cursor)>cursor) return;
      recent.delete(scope);
      recent.set(scope,next);
      if (recent.size>128) recent.delete(recent.keys().next().value!);
      disk?.save(next);
    }
  };
}
