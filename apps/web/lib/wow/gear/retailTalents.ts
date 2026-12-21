import { decodeMythicTalentImport } from "@/components/wow/mythic/mythicTalentImport";
import type { CombatPolicy } from "./combatPolicy";

// SimC trait_data.inc, specialization 72. These are learned buttons, not
// buffs: a passive effect may still trigger a buff without its active button.
const furyTalents = [
  ["bloodthirst", 23881], ["raging-blow", 85288], ["rampage", 184367],
  ["recklessness", 1719], ["avatar", 107574],
] as const;

export function missingRetailButtons(spec: string, code?: string): string[] | undefined {
  if (spec !== "fury-warrior" || !code) return;
  const tree = decodeMythicTalentImport(code);
  // A zero hash (including SimC exports) cannot establish the node order.
  if (!tree.ok || !tree.hashChecked || tree.specId !== 72) return;
  return furyTalents.filter(([, spell]) => !tree.selectedSpellIds.includes(spell)).map(([key]) => key);
}

export function conflictsWithRetailBuild(policy: CombatPolicy | undefined, code: string) {
  if (!policy) return false;
  const missing = missingRetailButtons(policy.spec, code);
  return !!missing && policy.rules.some(rule => missing.includes(rule.ability));
}
