import type { CharacterAuditSnapshot } from "../characterAudit";
import { parseAuctionGearEncounter } from "../auctionGearScenarios";

export const retailEndpoint = "/api/wow/auction-gear-plans";

export function accountCharacterTab(tab: string) {
  return ["overview","builds","gear","weekly","history"].includes(tab);
}

// The server resolves this slug against the current Battle.net session. Never send
// gear, talents or cached scores from the account page to the Retail endpoint.
export function retailCalibration(snapshot: CharacterAuditSnapshot | null | undefined, locale: "ru" | "en",
  encounter: {scenario:string;fightLengthSeconds:number;targets:number} = parseAuctionGearEncounter({})) {
  if (!snapshot?.slug || !snapshot.activeTalentLoadout ||
    !["melee","ranged"].includes(snapshot.specialization.role)) return null;
  return JSON.stringify({characterSlug:snapshot.slug, locale, scenario:encounter.scenario,
    fightLengthSeconds:encounter.fightLengthSeconds, targets:encounter.targets});
}

// An unopened or still-initializing picker inherits the profile's default.
// An explicit null from the picker suppresses speculative work during a search.
export function activeCalibration(profile: string | null, picker: string | null | undefined) {
  return profile && picker !== undefined ? picker : profile;
}
