import {decodeMythicTalentImport} from "@/components/wow/mythic/mythicTalentImport";
import {holySpellIds} from "./healing";

// Only use a tree layout matching the priest order checked against
// 12.1.7.71319. A zero hash cannot identify the tree used by the character.
export function holyTalents(code:string) {
  const tree=decodeMythicTalentImport(code);
  if(!tree.ok||tree.specId!==257||!tree.hashChecked)return null;
  return holySpellIds.filter(id=>tree.selectedSpellIds.includes(id));
}

export function hasAtonement(code:string) {
  const tree=decodeMythicTalentImport(code);
  return !!(tree.ok&&tree.specId===256&&tree.hashChecked&&tree.selectedSpellIds.includes(81749));
}
