import "server-only";
import { withAuctionGearDisplay } from "./auctionGearResult";
import { getAuctionGearSearch } from "./auctionGearSearchStore";
import { getActiveAuctionGearJob } from "./auctionGearJobs";

/** Restore only public DTOs owned by the authenticated caller, never context. */
export function recoverAuctionGearSearch(owner: string, searchId: string, characterSlug: string, locale: "en" | "ru") {
  const entry = getAuctionGearSearch(owner, searchId);
  if (!entry || entry.context.input.characterSlug !== characterSlug || entry.context.input.locale !== locale || !entry.latestSearchResult) return null;
  const { context } = entry;
  return {
    kind: "recovery" as const,
    search: { market: context.publicMarket, profileFingerprint: context.profileFingerprint,
      scenario: context.input.scenario,
      ...(context.input.combatPolicy?{combatPolicy:context.input.combatPolicy}:{}),
      ...(context.input.fightLengthSeconds !== undefined ? { fightLengthSeconds: context.input.fightLengthSeconds } : {}),
      ...(context.input.targets !== undefined ? { targets: context.input.targets } : {}),
      ...(context.input.compareScenarios ? { compareScenarios: context.input.compareScenarios } : {}), objective: context.input.objective ?? "dps", coverage: context.coverage, ...entry.latestSearchResult,
      ...(context.input.enhancementMode !== undefined ? { enhancementMode: context.input.enhancementMode } : {}) },
    assembly: entry.latestAssemblyResult ? withAuctionGearDisplay({ ...entry.latestAssemblyResult,
      ...(context.input.enhancementMode !== undefined ? { enhancementMode: context.input.enhancementMode } : {}) }) : null,
    excludedOptionIds: [...(entry.excludedOptionIds ?? [])],
    excludedVariantKeys: [...(entry.excludedVariantKeys ?? [])],
    activeJob: getActiveAuctionGearJob(owner, searchId),
    // Recovery does not contact Blizzard or run a simulation. A subsequent
    // resume/assembly verifies the mechanical snapshot and current market.
    needsRefresh: true as const,
  };
}
