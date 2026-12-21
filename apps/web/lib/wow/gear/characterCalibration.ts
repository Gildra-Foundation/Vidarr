import rules from "../../../../../scripts/forever-auction/equipment-rules.json";
import type { CharacterAuditSnapshot } from "../characterAudit";
import { parseAuctionGearEncounter } from "../auctionGearScenarios";

export const retailEndpoint = "/api/wow/auction-gear-plans";

export function accountCharacterTab(tab: string) {
  return ["overview","builds","gear","weekly","history"].includes(tab);
}

// The server resolves this slug against the current Battle.net session. Never send
// gear, talents or cached scores from the account page to the Retail endpoint.
export function retailCalibration(snapshot: CharacterAuditSnapshot | null | undefined, locale: "ru" | "en",
  encounter: {scenario:string;fightLengthSeconds:number;targets:number;combatPolicy?:import("./combatPolicy").CombatPolicy} = parseAuctionGearEncounter({})) {
  if (!snapshot?.slug || !snapshot.activeTalentLoadout ||
    !["melee","ranged"].includes(snapshot.specialization.role)) return null;
  return JSON.stringify({characterSlug:snapshot.slug, locale, scenario:encounter.scenario,
    fightLengthSeconds:encounter.fightLengthSeconds, targets:encounter.targets,combatPolicy:encounter.combatPolicy});
}

// An unopened or still-initializing picker inherits the profile's default.
// An explicit null from the picker suppresses speculative work during a search.
export function activeCalibration(profile: string | null, picker: string | null | undefined) {
  return profile && picker !== undefined ? picker : profile;
}

export const foreverEndpoint = "/api/wow/forever/auction";
type Profile = Record<string, unknown>;
type Player = {race?: string | number};
type House = {id:number; faction:number};
const {races,factions} = rules;
type Race = keyof typeof races;

export function foreverFaction(profile?: Profile) {
  const data = profile as { player?: Player; raid?: {parties?:{players?:Player[]}[]} } | undefined;
  const race = (data?.raid ? data.raid.parties?.[0]?.players?.[0] : data?.player)?.race;
  const name = (Object.keys(races) as Race[]).find(key => key === race || races[key] === race);
  return name ? factions[name] || undefined : undefined;
}

export function defaultHouse(faction?: number) {
  return faction === 2 ? 113 : 111;
}

export function foreverCalibration({profile, demo, house, budgetGold, encounter, combatPolicy}: {
  combatPolicy?:import("./combatPolicy").CombatPolicy;
  profile?: Profile; demo?: string; house: number; budgetGold: number;
  encounter?: {scenario:string;fightLengthSeconds:number;targets:number};
}) {
  return JSON.stringify({profile, demo, source:"market", house, mode:"quick", budgetGold, encounter, combatPolicy});
}

export function savedCalibration(profile?: Profile) {
  const faction = foreverFaction(profile);
  if (!faction) return null;
  return foreverCalibration({profile,house:defaultHouse(faction),budgetGold:10000});
}

// Opening the account can precede the very first visit to the auction. The
// options endpoint establishes the session and populates the worker directory.
// No prices, bags or listings are needed to measure the equipped character.
export function confirmSavedHouse(request: {profile: Profile; house: number},
  options: {signedIn?: boolean; houses?: House[]}) {
  const faction = foreverFaction(request.profile);
  if (!options.signedIn || !faction || !Array.isArray(options.houses)) return null;
  const allowed = options.houses.filter(h => h.faction === faction || h.faction === 3);
  return (allowed.find(h => h.id === request.house) ?? allowed[0])?.id ?? null;
}
