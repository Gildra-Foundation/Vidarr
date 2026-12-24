import type { TalentSpecTheme } from "../talentSpecThemes";

// Only native personal damage has been exercised for these Armory controls.
const personalDamage = new Set([66, 73, 104, 250, 268, 581, 105, 264, 1473]);

export function auctionDamageScope(theme?: Pick<TalentSpecTheme, "role" | "specId">) {
  if (!theme) return null;
  if (theme.role === "melee" || theme.role === "ranged") return "damage";
  if (theme.specId === 256) return "experimental-priest";
  if (theme.specId === 257 || theme.specId === 1468) return "blizzard";
  return personalDamage.has(theme.specId) ? "personal" : null;
}
