import { gearNumbers, numericField } from "./auctionGearCore";
import { readAuctionWeights } from "./auctionGearWeights";
import { supportedAuctionModifiers } from "./gearItemModifiers";
import { createHash } from "node:crypto";
import { isTwoHandWeapon, supportsTitanGrip, validateGearLoadout, preparedEquipment, resolveEquipment, type GearLoadoutItem } from "./gearCompatibility";
import type { GearCandidate, GearCandidateVariant } from "./gearCandidates";

export type GearSimulationScenario = "single-target" | "aoe" | "execute";
// Independent of the stored editor schema. Bump when compiled action semantics change.
export const gearPolicyCompiler = "simc-policy-v3";
export const nativeGearSimulationContract = "native-apl-v1";
// Type 51 drop-level scaling now applies the Midnight squish to era 1.
// The upstream SimC revision is unchanged, so exclude pre-fix measurements here.
export const nativeGearMeasurementContract = "native-dps-mean-v4";
export const auctionMeasurementContract = `${nativeGearMeasurementContract}:auction-100-750-caveats-v1`;

/** Native gear ranking uses unrounded means/standard errors. An older worker
 * must fail closed instead of silently relabelling integer DPS as precise. */
export function nativeGearSimulationMeasurement(value: unknown) {
  if (!value || typeof value !== "object") throw new Error("invalid_simulation_result");
  const result = value as { dps: number; dpsMean: number; dpsError: number; confidence: number; iterations: number; engine: string; auctionWeightsV1?: unknown; simcModelWarningV1?: unknown; furyWithoutLeechHealingV1?: unknown };
  if ((result.simcModelWarningV1 !== undefined && typeof result.simcModelWarningV1 !== "boolean") ||
      !Number.isFinite(result.dpsMean) || result.dpsMean <= 0 ||
      !Number.isSafeInteger(result.dps) || result.dps !== Math.round(result.dpsMean) ||
      !Number.isFinite(result.dpsError) || result.dpsError < 0 || result.confidence !== 95 ||
      !Number.isSafeInteger(result.iterations) || result.iterations <= 0 ||
      typeof result.engine !== "string" || !result.engine.startsWith("SimulationCraft")) throw new Error("invalid_simulation_result");
  const weights = result.auctionWeightsV1 ? readAuctionWeights(result.auctionWeightsV1) : undefined;
  return { ...(weights ? { auctionWeightsV1: weights } : {}), dps: result.dpsMean, dpsError: result.dpsError, confidence: result.confidence,
    iterations: result.iterations, engine: result.engine,
    ...(result.simcModelWarningV1 === true ? {simcModelWarningV1: true as const} : {}),
    ...(result.furyWithoutLeechHealingV1 === true ? {furyWithoutLeechHealingV1: true as const} : {}) };
}

export type GearCustomization = {
  enchantId?: number;
  gemIds?: number[];
};

export type SimcGearChange = {
  slot: string;
  itemId: number;
  bonusIds: number[];
  contextId?: number;
  modifiers?: Array<{type:number;value:number}>;
  enchantId?: number;
  gemIds?: number[];
};

type RawEquippedItem = {
  item?: { id?: number };
  slot?: { type?: string };
  bonus_list?: number[];
  inventory_type?: { type?: string };
};

const simcSlotByBattleNet: Record<string, string> = {
  HEAD: "head", NECK: "neck", SHOULDER: "shoulder", BACK: "back", SHIRT: "shirt",
  CHEST: "chest", WAIST: "waist", WRIST: "wrist", HANDS: "hands", LEGS: "legs",
  FEET: "feet", FINGER_1: "finger1", FINGER_2: "finger2", TRINKET_1: "trinket1",
  TRINKET_2: "trinket2", MAIN_HAND: "main_hand", OFF_HAND: "off_hand", TABARD: "tabard",
};

// Slot-level transport guard, not an enchant compatibility proof. The pinned
// catalog resolver separately checks the item level, class, subclass and inventory mask.
const enchantableSlots = new Set(["HEAD", "NECK", "SHOULDER", "BACK", "CHEST", "WAIST", "WRIST", "HANDS", "LEGS", "FEET", "FINGER_1", "FINGER_2", "MAIN_HAND", "OFF_HAND"]);
const socketableSlots = new Set(["HEAD", "NECK", "WRIST", "WAIST", "FINGER_1", "FINGER_2"]);

function integerId(value: unknown) {
  return Number.isInteger(value) && Number(value) > 0 && Number(value) <= 10_000_000;
}

function equippedItems(equipment: Record<string, unknown>) {
  return Array.isArray(equipment.equipped_items) ? equipment.equipped_items as RawEquippedItem[] : [];
}

export function selectGearVariant(candidate: GearCandidate, key: string): GearCandidateVariant {
  const variant = candidate.variants.find((entry) => entry.key === key);
  if (!variant) throw new Error("simulation_variant_not_found");
  if (!supportedAuctionModifiers(variant.modifiers??[])) throw new Error("unsupported_item_modifiers");
  return variant;
}

type GearChangeInput = {
  slotType: string;
  candidate: GearCandidate;
  variantKey: string;
  customization?: GearCustomization;
  equipment: Record<string, unknown>;
  loadout?: GearLoadoutItem[];
};

export function prepareGearChange(input: GearChangeInput): SimcGearChange {
  return buildGearChange(input);
}

// Only the loadout builder can supply a spec for an already checked final set.
// A standalone change still has to prove that it fits the rest of the gear.
function buildGearChange(input: GearChangeInput, checkedSpec?: number): SimcGearChange {
  const slotType = input.slotType.toUpperCase();
  const simcSlot = simcSlotByBattleNet[slotType];
  if (!simcSlot || !input.candidate.eligible || input.candidate.slotType !== slotType) throw new Error("candidate_slot_mismatch");
  const variant = selectGearVariant(input.candidate, input.variantKey);
  const equipped = equippedItems(input.equipment);
  // The same item/bonuses can still change context, modifiers or customization.
  // Submit the exact replacement to native simulation instead of aborting a search.
  if (input.candidate.constraints.uniqueEquipped && equipped.some((item) => item.slot?.type !== slotType && item.item?.id === input.candidate.itemId)) {
    throw new Error("unique_equipped_conflict");
  }
  if (slotType === "MAIN_HAND" && isTwoHandWeapon(input.candidate.inventoryType) && !supportsTitanGrip(input.candidate.compatibility.specId, input.candidate.itemSubclassId) && equipped.some((item) => item.slot?.type === "OFF_HAND" && item.item?.id)) {
    throw new Error("two_hand_requires_offhand_removal");
  }
  if (checkedSpec === undefined || checkedSpec !== input.candidate.compatibility.specId) {
    if (input.loadout) validateGearLoadout([
      ...input.loadout.filter((item) => item.slotType !== slotType),
      candidateLoadoutItem(input.candidate),
    ], input.candidate.compatibility.specId);
    else if (input.candidate.constraints.limitCategoryId) throw new Error("equipment_constraints_unverified");
  }
  const enchantId = input.customization?.enchantId;
  const gemIds = input.customization?.gemIds ?? [];
  const exactSockets = variant.resolution?.enhancements?.status === "verified" ? variant.resolution.enhancements.socketColors : undefined;
  if (enchantId !== undefined && (!integerId(enchantId) || !enchantableSlots.has(slotType))) throw new Error("invalid_enchant_for_slot");
  if (gemIds.length > 3 || gemIds.some((id, index) => exactSockets
    ? (id !== 0 && (!integerId(id) || !exactSockets[index]))
    : !integerId(id)) || (gemIds.length > 0 && !exactSockets && !socketableSlots.has(slotType))) throw new Error("invalid_gems_for_slot");
  return {
    slot: simcSlot,
    itemId: input.candidate.itemId,
    bonusIds: [...variant.bonusIds],
    ...(variant.contextId ? {contextId:variant.contextId}:{}),
    ...(variant.modifiers?.length ? {modifiers:[...variant.modifiers]}:{}),
    ...(enchantId ? { enchantId } : {}),
    ...(gemIds.length ? { gemIds: [...gemIds] } : {}),
  };
}

export function gearComparisonFingerprint(input: {
  profileFingerprint: string;
  talentLoadout: string;
  scenario: GearSimulationScenario;
  duration: number;
  targets: number;
  change?: SimcGearChange;
  changes?: SimcGearChange[];
  engineVersion?: string;
} & ({ actionListMode: "native"; rules?: never } | {actionListMode:"gear-policy"; combatPolicy:import("./gear/combatPolicy").CombatPolicy} | { actionListMode?: "custom"; rules: string[] })) {
  const contract = input.actionListMode === "native" || input.actionListMode==="gear-policy" ? { ...input, simulationContract: nativeGearSimulationContract,
    measurementContract: nativeGearMeasurementContract, ...(input.actionListMode==="gear-policy"?{compiler:gearPolicyCompiler}:{}) } : input;
  return createHash("sha256").update(JSON.stringify(contract)).digest("hex");
}

export function compareGearSimulationResults(
  baseline: { dps: number; dpsError: number; confidence: number; simcModelWarningV1?: true },
  candidate: { dps: number; dpsError: number; confidence: number; simcModelWarningV1?: true },
) {
  const values = gearNumbers(17,new Float64Array([
    numericField(baseline.dps), numericField(baseline.dpsError), baseline.confidence || 95,
    numericField(candidate.dps), numericField(candidate.dpsError), candidate.confidence || 95,
  ]),[],6);
  if (!values.length) throw new Error("invalid_simulation_result");
  const [deltaDps,deltaPercent,confidence,marginDps,marginPercent,significant] = values;
  return { ...(baseline.simcModelWarningV1 || candidate.simcModelWarningV1 ? {simcModelWarningV1: true as const} : {}),
    baselineDps: baseline.dps, candidateDps: candidate.dps, deltaDps, deltaPercent, confidence,
    uncertainty: {marginDps, marginPercent, significant: Boolean(significant)} };
}

export function candidateLoadoutItem(candidate: GearCandidate): GearLoadoutItem {
  return { slotType: candidate.slotType, itemId: candidate.itemId, inventoryType: candidate.inventoryType,
    itemSubclassId: candidate.itemSubclassId, ...candidate.constraints };
}
type GearLoadoutInput = {
  selections: Array<{candidate: GearCandidate; variantKey: string; customization?: GearCustomization}>;
  equipment: Record<string, unknown>; loadout: GearLoadoutItem[]; specId: number;
};

export function prepareGearLoadout(input: GearLoadoutInput) {
  const { changes, equipment, removedSlots } = resolveGearLoadout(input);
  return { changes, equipment, removedSlots };
}

export function resolveGearLoadout(input: GearLoadoutInput, selectedSlots?: readonly string[]) {
  const replaced = new Set(input.selections.map((s)=>s.candidate.slotType));
  const { final, removeOffhand, removesEquipped } = resolveEquipment(input.loadout,
    input.selections.map(s => candidateLoadoutItem(s.candidate)), input.specId, selectedSlots);
  const equipment = removeOffhand ? {...input.equipment, equipped_items: equippedItems(input.equipment).filter((item)=>item.slot?.type !== "OFF_HAND")} : input.equipment;
  // Check raw equipped items, variants, gems and enchants for every replacement.
  // Slot uniqueness, limits and weapon compatibility were checked together above.
  const changes = input.selections.map(({candidate,variantKey,customization})=>buildGearChange({slotType:candidate.slotType,candidate,variantKey,customization,equipment: {
    ...equipment, equipped_items: equippedItems(equipment).filter(item=>!replaced.has(item.slot?.type ?? "") || item.slot?.type === candidate.slotType),
  },loadout: final}, input.specId));
  return { changes, equipment, loadout: final, removedSlots: removesEquipped ? ["OFF_HAND"] : [] };
}

/** Eligible offers have one specialization. Validate their immutable SimC input
 * once. Rust still checks every combined loadout, including raw unique items. */
export function prepareAuctionEquipment<T extends GearLoadoutInput["selections"][number]>(
    input: Omit<GearLoadoutInput,"selections">, eligible: T[], selected: readonly string[]) {
  const rows = new Map(eligible.map((offer,i) => [offer,i+input.loadout.length]));
  const resolve = preparedEquipment(input.loadout,eligible.map(o => candidateLoadoutItem(o.candidate)),
    input.specId,selected,equippedItems(input.equipment));
  const checked = new Set<T>();
  return (purchases: T[]) => {
    const result = resolve(purchases.map(o => rows.get(o)!));
    for (const offer of purchases) if (!checked.has(offer)) {
      buildGearChange({...offer, slotType:offer.candidate.slotType, equipment:{}},input.specId);
      checked.add(offer);
    }
    return result;
  };
}
