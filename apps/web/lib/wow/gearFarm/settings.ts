import {parseAuctionGearEncounter} from "../auctionGearScenarios";
import { auctionGearSlots, parseAuctionGearSlots } from "../auctionGearSelection";
import {resourceKeys} from "./resources";
import type { GearFarmSettings } from "./types";

export const farmDungeonDifficulties = ["normal", "heroic", "mythic", "mythic-plus"] as const;
export const farmRaidDifficulties = ["raid-finder", "normal", "heroic", "mythic"] as const;

/** Request bounds, not a claim that every accepted key has verified rewards. */
export const farmMythicKeyBounds = { min: 2, max: 99 } as const;

/** Shared by HTTP, recovered-job identity and the trusted-snapshot runner.
 * Omitted settings preserve the original Normal/LFR scope. Coercion, unknown
 * difficulties and keys attached to another mode are rejected, never ignored. */
export function normalizeFarmSettings(input: Partial<Record<typeof resourceKeys[number],unknown>> & {
  combatPolicy?: unknown; fightLengthSeconds?: unknown; targets?: unknown;
  importId?:unknown; mode?: unknown; scenario?: unknown; objective?: unknown;
  sources?: unknown; enhancementMode?: unknown; budgetGold?: unknown;
  depth?: unknown; excludedSources?: unknown; excludedItems?: unknown; excludedBosses?: unknown;
  thisWeek?: unknown; vault?: unknown;
  selectedSlots?: unknown;
  dungeonDifficulty?: unknown;
  raidDifficulty?: unknown;
  mythicKeyLevel?: unknown;
} = {}): GearFarmSettings {
  const dungeonDifficulty = input.dungeonDifficulty === undefined ? "normal" : input.dungeonDifficulty;
  const raidDifficulty = input.raidDifficulty === undefined ? "raid-finder" : input.raidDifficulty;
  if (!farmDungeonDifficulties.some(value => value === dungeonDifficulty) ||
    !farmRaidDifficulties.some(value => value === raidDifficulty)) throw new Error("invalid_farm_settings");
  if (dungeonDifficulty === "mythic-plus") {
    if (!Number.isSafeInteger(input.mythicKeyLevel) || Number(input.mythicKeyLevel) < farmMythicKeyBounds.min ||
      Number(input.mythicKeyLevel) > farmMythicKeyBounds.max) throw new Error("invalid_farm_settings");
  } else if (input.mythicKeyLevel !== undefined) throw new Error("invalid_farm_settings");
  let selectedSlots;
  if (input.selectedSlots !== undefined) {
    try { selectedSlots = parseAuctionGearSlots(input.selectedSlots); }
    catch { throw new Error("invalid_farm_settings"); }
  }
  const extra: Partial<GearFarmSettings> = {};
  if(input.combatPolicy!==undefined || input.fightLengthSeconds!==undefined || input.targets!==undefined) {
    const {fightLengthSeconds,targets,combatPolicy}=parseAuctionGearEncounter(input);
    Object.assign(extra,{fightLengthSeconds,targets,...(combatPolicy?{combatPolicy}:{})});
  }
  if(input.importId!==undefined) {
    if(typeof input.importId!=="string"||!/^([a-f0-9]{8})-([a-f0-9]{4}-){3}[a-f0-9]{12}$/.test(input.importId))throw new Error("invalid_farm_settings");
    extra.importId=input.importId;
  }
  for (const key of ["thisWeek", "vault"] as const) {
    if (input[key] !== undefined && typeof input[key] !== "boolean") throw new Error("invalid_farm_settings");
    if (input[key]) extra[key] = true;
  }
  if (input.depth !== undefined) {
    if (!Number.isSafeInteger(input.depth) || Number(input.depth) < 0) throw new Error("invalid_farm_settings");
    if (input.depth) extra.depth = Number(input.depth);
  }
  for (const key of ["excludedSources", "excludedItems", "excludedBosses"] as const) {
    const values = input[key];
    if (values === undefined) continue;
    if (!Array.isArray(values) || values.length > (key === "excludedSources" ? 16 : 48) ||
        values.some(v => key === "excludedSources" ? typeof v !== "string" || !/^[a-z][a-z-]{1,39}$/.test(v)
          : !Number.isSafeInteger(v) || v < 1 || v > 99999999)) throw new Error("invalid_farm_settings");
    if (values.length) Object.assign(extra, { [key]: [...new Set(values)].sort() });
  }
  for (const key of resourceKeys) {
    const v=input[key];
    if (v===undefined || v===0) continue;
    if (typeof v!=="number" || !Number.isSafeInteger(v) || v<0 || v>(key==="charges"?8:9999)) throw new Error("invalid_farm_settings");
    extra[key]=v;
  }
  const fields = {
    mode: ["quick", "full"], scenario: ["single-target", "aoe", "execute"], objective: ["efficient", "dps"],
    sources: ["loot", "combined"], enhancementMode: ["equipment", "enhanced"],
  } as const;
  for (const key of Object.keys(fields) as (keyof typeof fields)[]) {
    const value = input[key];
    if (value === undefined || value === fields[key][0]) continue;
    if (!fields[key].some(v => v === value)) throw new Error("invalid_farm_settings");
    Object.assign(extra, { [key]: value });
  }
  if (extra.vault && (extra.thisWeek || extra.sources || extra.enhancementMode)) throw new Error("invalid_farm_settings");
  if (extra.sources === "combined" || extra.enhancementMode === "enhanced") {
    if (typeof input.budgetGold !== "number" || !Number.isSafeInteger(input.budgetGold) ||
        input.budgetGold < 1 || input.budgetGold > 10_000_000) throw new Error("invalid_farm_settings");
    extra.budgetGold = input.budgetGold;
  } else if (input.budgetGold !== undefined) throw new Error("invalid_farm_settings");
  return {
    ...extra,
    ...(selectedSlots && selectedSlots.length < auctionGearSlots.length ? { selectedSlots } : {}),
    dungeonDifficulty: dungeonDifficulty as GearFarmSettings["dungeonDifficulty"],
    raidDifficulty: raidDifficulty as GearFarmSettings["raidDifficulty"],
    ...(dungeonDifficulty === "mythic-plus" ? { mythicKeyLevel: Number(input.mythicKeyLevel) } : {}),
  };
}
