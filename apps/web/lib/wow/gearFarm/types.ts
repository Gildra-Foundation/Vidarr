import type { GearPlannerItemData } from "../gearPlannerPresentation";

export type FarmDungeonDifficulty = "normal" | "heroic" | "mythic" | "mythic-plus";
export type FarmRaidDifficulty = "raid-finder" | "normal" | "heroic" | "mythic";
export type GearFarmSettings = import("./resources").Resources & {
  depth?: number; excludedSources?: string[]; excludedItems?: number[]; excludedBosses?: number[];
  thisWeek?: boolean; vault?: boolean;
  mode?: "quick" | "full";
  scenario?: import("../gearSimulation").GearSimulationScenario;
  objective?: "efficient" | "dps";
  sources?: "loot" | "combined";
  enhancementMode?: "equipment" | "enhanced";
  budgetGold?: number;
  selectedSlots?: import("../auctionGearSelection").AuctionGearSlot[];
  dungeonDifficulty: FarmDungeonDifficulty;
  raidDifficulty: FarmRaidDifficulty;
  mythicKeyLevel?: number;
};
export type FarmUnsupportedReason = "difficulty_unverified" | "reward_sequence_unverified" | "source_unavailable" | "world_rewards_unverified";
export type FarmAccess = "level_condition_met" | "unlock_unverified" | "level_locked" | "gear_locked";
export type FarmProgress = {
  phase: "sources" | "rewards" | "simulating" | "market" | "sets" | "enhancements";
  completed: number;
  total: number;
};
export type FarmTarget = GearPlannerItemData & {
  upgrade?: {crest:import("./resources").Crest; cost:number; from:number; rank:number};
  catalyst?: {itemId:number;name:string};
  roleGain?: ReturnType<typeof import("./role").roleComparison>;
  tokenId?: number; tokenName?: string;
  itemId: number;
  entityId: string;
  name: string;
  slotType: string;
  currentItemId: number;
  currentItemLevel: number;
  currentItem?: GearPlannerItemData;
  encounterId: number;
  encounterName: string;
  verification: "simulated" | "item_level" | "scaling_unverified" | "not_upgrade" | "variant_verified";
  itemLevel?: number;
  requiredLevel?: number;
  deltaDps?: number;
  deltaPercent?: number;
  marginPercent?: number;
  bonusIds?: number[];
  contextId?: number;
  evidence?: { build: string; sourceHash: string; contextPickerId: number; treeIds: number[] };
  modifiers?: Array<{
    type: number;
    value: number;
  }>;
};
export type FarmActivity = {
  vault?: boolean;
  id: string;
  name: string;
  slug: string;
  instanceEntityId?: string;
  journalInstanceId?: number;
  imageUrl?: string;
  difficulty: FarmDungeonDifficulty | FarmRaidDifficulty | "world";
  difficultyId?: number;
  mythicKeyLevel?: number;
  unsupportedReason?: FarmUnsupportedReason;
  access: FarmAccess;
  unlockLevel?: number;
  minLevel?: number;
  minItemLevel?: number;
  recommendedItemLevel?: number;
  queueMinItemLevel?: number;
  queueGearSatisfied?: boolean;
  group: "dungeon" | "raid";
  sourceUrl: string;
  sourceVerifiedAt: string;
  targets: FarmTarget[];
  bosses?: { id: number; name: string }[];
  lootItemsChecked: number;
  variantsUnverified: number;
};
export type FarmLoadout = {
  comparisons?: Partial<Record<"single-target"|"aoe",{deltaDps:number;percent:number;significant:boolean}>>;
  consumables?: {itemId: number; name?: string; kind: "gem" | "enchant"; quantity: number; priceCopper: number}[];
  enhancements?: {slotType: string; enchant?: string; gems: string[]}[];
  route: string[]; costCopper: number; deltaDps: number; deltaPercent: number; marginPercent: number; dps: number;
  items: { activityId: string; target: FarmTarget; auctionId?: number; priceCopper?: number; quantity?: number; variantKey?: string }[];
};
export type GearFarmResult = {
  removedPlans?: number;
  role?: "tank" | "healer";
  week?: { killed: number[]; resetAt?: string };
  plan?: FarmLoadout;
  alternatives?: { cheap: FarmLoadout; fast: FarmLoadout; dps: FarmLoadout };
  enhancementStatus?: "unavailable" | "no_gain" | "applied";
  market?: { status: "available" | "unavailable"; updatedAt?: string; variants: number; measured: number };
  character: {
    name: string;
    level: number;
    equippedItemLevel: number;
    specId: number;
  };
  activities: FarmActivity[];
  engine?: string;
  baselineDps?: number;
  checkedAt: string;
  profileFingerprint: string;
  settings?: GearFarmSettings;
  coverage: {
    moreMarket?: boolean; enhancedSets?: number; remaining?: number; sets?: number; cacheHits?: number; executions?: number; weighted?: number;
    instancesChecked: number;
    lootItemsChecked: number;
    exactVariants: number;
    simulations: number;
    searchLimited: boolean;
    unsupportedSources?: string[];
  };
};
export type GearFarmInput = {
  characterSlug: string;
  locale: "ru" | "en";
} & Partial<GearFarmSettings>;
export type GearFarmJob = {
  queuePosition?: number;
  id: string;
  status: "queued" | "running" | "completed" | "failed" | "cancelled";
  progress: FarmProgress | null;
  result: GearFarmResult | null;
  error: string | null;
};
