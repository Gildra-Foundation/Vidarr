import {tankRouteEligible} from "./tankComparison";
import {healingDecision} from "./healingComparison";
import {modelChange,type RoleProfile} from "./roleModel";
import type { FarmTarget } from "./types";

export function roleComparison(target: FarmTarget, role: string, profile?:RoleProfile) {
  if (role !== "tank" && role !== "healer") return;
  if (target.verification !== "variant_verified" || !target.stats ||
      target.currentItemId && !target.currentItem?.stats) return;
  const metric = role === "tank" ? "stamina" : "intellect";
  const delta = (key: string) => {
    const value = (stats: Record<string, number>) => key === "intellect"
      ? stats.intellect ?? stats.agiint ?? stats.strint ?? stats.stragiint ?? 0 : stats[key] ?? 0;
    return value(target.stats!) - value(target.currentItem?.stats ?? {});
  };
  const gain = delta(metric);
  if (!Number.isFinite(gain)) return;
  const change={ metric, gain, haste: delta("haste_rating"), mastery: delta("mastery_rating"),
    versatility: delta("versatility_rating"), crit: delta("crit_rating") } as const;
  const model=profile && modelChange(profile,role,change);
  if (model ? model.percent<=0.001 : gain<=0)return;
  return {...change,model};
}

export function supportsHealerRoute(t:FarmTarget) {
  const model=t.roleGain?.model;
  return t.verification==="variant_verified"&&t.roleGain?.metric==="intellect"&&!!model&&
    model.before>0&&model.after>model.before&&Number.isFinite(model.percent)&&model.percent>0.001&&
    Math.abs(100*(model.after/model.before-1)-model.percent)<1e-8&&healingDecision(model,t.roleGain.mastery).eligible;
}

export function supportsRoleRoute(t:FarmTarget) {
  if(t.roleGain?.metric!=="stamina")return supportsHealerRoute(t);
  const {gain,model}=t.roleGain;
  if(t.verification!=="variant_verified"||!Number.isFinite(gain)||!tankRouteEligible(t.tank))return false;
  // A saved comparison can outlive variant verification or the original stat model.
  if(!model)return gain>0;
  const {before,after,percent}=model;
  return before>0&&after>before&&Number.isFinite(percent)&&percent>0.001&&
    Math.abs(100*(after/before-1)-percent)<1e-8;
}

export function rankRoleTargets(x:FarmTarget,y:FarmTarget) {
  return Number(supportsRoleRoute(y))-Number(supportsRoleRoute(x)) ||
    (y.roleGain?.model?.percent??0)-(x.roleGain?.model?.percent??0) ||
    (y.roleGain?.gain??0)-(x.roleGain?.gain??0) || x.itemId-y.itemId;
}
