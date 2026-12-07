// Read saved trusted-run results locally. Emit counters only, never a profile,
// account identifier, talent string, market credentials or raw loadout.
import assert from "node:assert/strict";
import {readFile} from "node:fs/promises";
import {isConfirmedFarmUpgrade} from "../lib/wow/gearFarm/recommendations.ts";
const paths = process.argv.slice(2);
assert(paths.length, "Pass at least one saved GearFarmResult file");
for (const path of paths) {
  const r=JSON.parse(await readFile(path,"utf8"));
  const slots=r.settings.selectedSlots;
  const allowed=slot=>!slots || slots.includes(slot);
  assert(r.engine.startsWith("SimulationCraft") && r.baselineDps>0);
  const confirmed=[];
  for(const activity of r.activities) for(const t of activity.targets) {
    assert(allowed(t.slotType));
    if(t.verification!=="simulated") continue;
    assert.equal(activity.access,"level_condition_met");
    assert(isConfirmedFarmUpgrade(t));
    assert(t.itemLevel>0 && t.requiredLevel<=r.character.level && t.bonusIds.length);
    assert.match(t.evidence.sourceHash,/^[a-f0-9]{64}$/);
    confirmed.push(t);
  }
  if(r.plan) {
    const plan=r.plan;
    assert(plan.deltaDps>0 && plan.deltaPercent>plan.marginPercent);
    assert(Math.abs(plan.dps-r.baselineDps-plan.deltaDps)<1e-5);
    assert.equal(new Set(plan.items.map(i=>i.target.slotType)).size,plan.items.length);
    const lots=new Map();
    for(const entry of plan.items) {
      assert(allowed(entry.target.slotType));
      if(entry.auctionId) {
        assert(r.settings.sources==="combined" && entry.priceCopper>0 && r.market.status==="available");
        lots.set(entry.auctionId,entry.priceCopper);
      } else {
        assert(plan.route.includes(entry.activityId));
        assert(r.activities.some(a=>a.access==="level_condition_met" && a.id===entry.activityId &&
          a.targets.some(t=>t.itemId===entry.target.itemId && t.slotType===entry.target.slotType && t.itemLevel===entry.target.itemLevel)));
      }
    }
    for(const change of plan.enhancements??[]) assert(allowed(change.slotType));
    const spend=[...lots.values(),...(plan.consumables??[]).map(c=>c.priceCopper)].reduce((a,b)=>a+b,0);
    assert.equal(spend,plan.costCopper);
    assert(spend<=(r.settings.budgetGold??0)*10000);
  }
  console.log(JSON.stringify({settings:r.settings,level:r.character.level,engine:r.engine,coverage:r.coverage,
    confirmed:confirmed.length,market:r.market,enhancements:r.enhancementStatus,stops:r.plan?.route.length,
    slots:r.plan?.items.length,costCopper:r.plan?.costCopper,deltaDps:r.plan?.deltaDps}));
}
