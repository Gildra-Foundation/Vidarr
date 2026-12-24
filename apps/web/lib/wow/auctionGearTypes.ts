import type { AuctionGearEncounter } from "./auctionGearScenarios";
import type { AuctionEnhancementStageResult } from "./auctionGearEnhancementStage";
import type { GearCandidate } from "./gearCandidates";
import type { compareGearSimulationResults } from "./gearSimulation";

export type AuctionGearObjective = "value" | "dps";

export type AuctionGearOption = {
  customization?: { enchantId?: number; gemIds?: number[] };
  id: string;
  auctionId: number;
  quantity: number;
  costCopper: number;
  candidate: GearCandidate;
  variantKey: string;
};
export type GearPlanSimulation = {
  auctionWeightsV1?: import("./auctionGearWeights").AuctionWeights;
  simcModelWarningV1?: true;
  furyWithoutLeechHealingV1?: true;
  dps: number;
  dpsError: number;
  confidence: number;
  iterations: number;
  engine: string;
};
export type AuctionEquippedItem = {
  itemId: number;
  name: string;
  slotType: string;
  iconUrl?: string;
  quality?: number;
  itemClassId?: number;
  itemLevel?: number;
  requiredLevel?: number;
  stats?: Record<string, number>;
  effects?: string[];
  effectsVerified?: boolean;
  weapon?: { minDamage: number; maxDamage: number; dps: number; speedSeconds: number };
};
export type AuctionGearCostCoverage = { itemsCopper: number; totalCopper: number | null; coverage: "items_only" | "enhancement_compatibility_unverified" };
export type AuctionGearPurchase = {
  costBreakdown?: AuctionGearCostCoverage;
  auctionId: number;
  itemId: number;
  name: string;
  iconUrl?: string;
  quality?: number;
  itemClassId?: number;
  slotType: string;
  variantKey: string;
  itemLevel: number;
  requiredLevel?: number;
  bonusIds?: number[];
  contextId?: number;
  modifiers?: Array<{ type: number; value: number }>;
  stats?: Record<string, number>;
  weapon?: { minDamage: number; maxDamage: number; dps: number; speedSeconds: number };
  effects?: string[];
  effectsVerified?: boolean;
  currentItem?: AuctionEquippedItem;
  lotCostCopper: number;
  quantity: number;
};
export type AuctionGearComparison = ReturnType<typeof compareGearSimulationResults>;
export type AuctionGearConfirmed = {
  spentCopper: number;
  remainingCopper: number;
  purchases: AuctionGearPurchase[];
  removedSlots: string[];
  comparison: AuctionGearComparison;
};
export type AuctionGearPlan = {
  costBreakdown?: AuctionGearCostCoverage;
  budgetCopper: number;
  spentCopper: number;
  remainingCopper: number;
  purchases: AuctionGearPurchase[];
  removedSlots: string[];
  comparison: AuctionGearComparison;
  engine: string;
  simulations: number;
  searchLimited: boolean;
  optionsConsidered: number;
};
export type AuctionPlanProgress = {
  phase: "market" | "catalog" | "variants" | "simulating" | "enhancements" | "scenarios";
  completed: number;
  total: number;
};
export type AuctionGearEvaluation = "upgrade" | "not_upgrade" | "inconclusive" | "requires_combination" | "pending";
export type AuctionGearSearchItem = AuctionGearPurchase & {
  optionId: string;
  comparison: AuctionGearComparison | null;
  evaluation: AuctionGearEvaluation;
};
export type AuctionGearSearchResult = {
  kind: "search";
  /** Absent only for legacy searches, which retain enhancement behavior. */
  enhancementMode?: import("./auctionGearEnhancementMode").AuctionGearEnhancementMode;
  objective?: AuctionGearObjective;
  searchId: string;
  selectedSlots: string[];
  budgetCopper: number;
  baseline: GearPlanSimulation;
  items: AuctionGearSearchItem[];
  searchComplete: boolean;
  /** Every affordable item/variant in this market snapshot has been inspected. */
  discoveryComplete?: boolean;
  /** No item or variant remains unverified because required data was unavailable. */
  dataComplete?: boolean;
  pendingItems: number;
  simulations: number;
  engine: string;
  searchLimited: boolean;
  optionsConsidered: number;
};
/** Counts in the canonical gear cursor. A prefix includes its current assignment
 * and all remaining suffixes, including any previously examined during warmup. */
export type AuctionGearPruningCounts = {
  substitutionBranches: string;
  procurementBranches: string;
  procurementAssignments: string;
  equipConflictBranches: string;
  equipConflictAssignments: string;
};
export type AuctionGearAssemblyResult = AuctionGearPlan & {
  replayId?: string;
  /** Response-only card indices for DPS, value and the two paid comparisons. */
  displayRanks?: [number,number,number,number];
  marketFinalized?: true;
  kind: "assembly";
  enhancementMode?: import("./auctionGearEnhancementMode").AuctionGearEnhancementMode;
  enhancementOptimization?: AuctionEnhancementStageResult;
  /** False when optional scenario comparisons still need a continuation. */
  scenarioComparisonsComplete?: boolean;
  scenarioComparisons?: Array<{ encounter: AuctionGearEncounter; baseline: GearPlanSimulation; candidates: Array<{ finalist: string; simulation: GearPlanSimulation; comparison: AuctionGearComparison }> }>;
  objective?: AuctionGearObjective;
  searchId: string;
  selectedSlots: string[];
  /** Best visited affordable upgrade whose gain is confirmed independently of the measured maximum. */
  bestConfirmed: AuctionGearConfirmed | null;
  /** Independent confirmed leaders among visited affordable sets; absent only in legacy results. */
  bestValueConfirmed?: AuctionGearConfirmed | null;
  bestDpsConfirmed?: AuctionGearConfirmed | null;
  exhaustiveComplete: boolean;
  combinationsChecked: number;
  /** Cartesian assignments skipped by a certified substitution, before budget/equip checks. */
  proofPrunedAssignments?: string;
  /** Absent for a legacy cursor whose historical branch counts are unknown. */
  pruningCounts?: AuctionGearPruningCounts;
  validCombinations: number;
  combinationKind: "effects";
  /** Exact effect-choice Cartesian upper bound, including incompatible and over-budget states. */
  combinationCount: string;
  discoveryComplete?: boolean;
  dataComplete?: boolean;
  /** Refreshed candidates and prices after market availability is revalidated. */
  updatedSearch?: AuctionGearSearchResult;
  marketChange?: {
    removedLots: number;
    repricedLots: number;
    quantityChangedLots: number;
    variantsChangedLots: number;
  };
};
export type AuctionGearSimulationCache = Record<string, GearPlanSimulation>;
/** Opaque effect-group identities include the native variant and equip constraints, never lot prices or IDs. */
export type AuctionGearIncumbent = { effects: string[]; simulation: GearPlanSimulation };
export type AuctionGearSearchCheckpoint = {
  version: 1 | 2;
  inputKey: string;
  nextOption: number;
  /** Required for v2 priority cursors; absent in legacy v1 canonical cursors. */
  optionOrder?: string[];
  baseline: GearPlanSimulation;
  simulationCache: AuctionGearSimulationCache;
  simulations: number;
};
export type AuctionGearAssemblyCheckpoint = {
  version: 3 | 4;
  quickScreenedOut?: number;
  nativeLotGroups?: 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 | 13 | 14;
  inputKey: string;
  /** Next mixed-radix effect-group assignment. Zero keeps the current item. */
  cursor: number[];
  /** Frozen cached-single scores keep useful-pair ordering stable across resumes. */
  pairScores: number[];
  /** Frozen before sorting the bounded pair prefix. Older checkpoints use single scores. */
  jointPairScores?: number[];
  /** Next pair in the deterministic early-evaluation order. */
  nextPair: number;
  /** Bounded complete-set warmup; null means it has not been prepared yet. These are flat effect-group indices. */
  seedSelections: number[][] | null;
  nextSeed: number;
  exhausted: boolean;
  baseline: GearPlanSimulation;
  best: { optionIds: string[]; simulation: GearPlanSimulation };
  bestConfirmed: { optionIds: string[]; simulation: GearPlanSimulation } | null;
  /** Finalist-precision measurements stay separate from screening and survive a yielded turn. */
  equipmentFinalistMeasurements?: Record<string, GearPlanSimulation>;
  /** Next single-effect group needed for preview cards before exact equipment verification. */
  nextEquipmentSingle?: number;
  /** Single-item cards use the same independent measurements as the exhaustive equipment pass. */
  preciseSingleCards?: true;
  /** Independent precise traversal, with its own cursor, winners and score cache. */
  equipmentVerification?: Omit<AuctionGearAssemblyCheckpoint, "equipmentVerification">;
  /** Legacy checkpoints without these fields replay cached traversal before claiming completion. */
  bestValueConfirmed?: { optionIds: string[]; simulation: GearPlanSimulation } | null;
  bestDpsConfirmed?: { optionIds: string[]; simulation: GearPlanSimulation } | null;
  simulationCache: AuctionGearSimulationCache;
  simulations: number;
  combinationsChecked: number;
  /** Cartesian assignments skipped by a certified substitution, before budget/equip checks. */
  proofPrunedAssignments?: string;
  /** Absent for a legacy cursor whose historical branch counts are unknown. */
  pruningCounts?: AuctionGearPruningCounts;
  validCombinations: number;
};
