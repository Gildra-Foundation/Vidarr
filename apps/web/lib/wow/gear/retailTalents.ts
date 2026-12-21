import { getTalentSpecTheme } from "@/lib/talentSpecThemes";
import { decodeMythicTalentImport, talentImportSnapshot } from "@/components/wow/mythic/mythicTalentImport";
import { missingGenerator, retailControls, type CombatPolicy } from "./combatPolicy";

// SimC trait_data.inc, specialization 72. These are learned buttons, not
// buffs: a passive effect may still trigger a buff without its active button.
const furyTalents = [
  ["bloodthirst", 23881], ["raging-blow", 85288], ["rampage", 184367],
  ["recklessness", 1719], ["avatar", 107574],
] as const;

export function missingRetailButtons(spec: string, code?: string): string[] | undefined {
  if (!code || (spec !== "fury-warrior" && !Object.hasOwn(retailControls, spec))) return;
  const tree = decodeMythicTalentImport(code);
  // A zero hash (including SimC exports) cannot establish the node order.
  if (!tree.ok || !tree.hashChecked || tree.specId !== getTalentSpecTheme(spec)?.specId) return;
  if (spec !== "fury-warrior") {
    const nodes = talentImportSnapshot.specs[tree.specId].nodes;
    return retailControls[spec].filter(button => {
      // Fire Blast can fall back to its class spell. The absence of the
      // improved talent alone does not make the button unavailable.
      if (!button.talentNode || button.baseSpell) return false;
      const node = nodes.find(row => row[0] === button.talentNode);
      return node?.[5].some(entry => entry[0] === button.spell) && !tree.selectedSpellIds.includes(button.spell);
    }).map(button => button.key);
  }
  return furyTalents.filter(([, spell]) => !tree.selectedSpellIds.includes(spell)).map(([key]) => key);
}

export function conflictsWithRetailBuild(policy: CombatPolicy | undefined, code: string) {
  if (!policy) return false;
  if (missingGenerator(policy)) return true;
  const missing = missingRetailButtons(policy.spec, code);
  return !!missing && policy.rules.some(rule => missing.includes(rule.ability));
}
