import { conflictsWithRetailBuild } from "../gear/retailTalents";
import {saveReplay} from "../gear/rotationReplay";
import {auctionGearProfileFingerprint} from "../auctionGearFingerprint";
import {measureTanks} from "./tank";
import {measureTier,tierId} from "./setBonus";
import {getFarmSeason} from "./season";
import {inventoryStore} from "./inventoryStore";
import {resolveInventory} from "./inventory";
import {assertInventoryProfile,type InventoryExport} from "../gear/simcImport";
import {hasAtonement,holyTalents} from "./holyTalents";
import {readRoleProfile} from "./roleModel";
import { roleComparison, supportsRoleRoute } from "./role";
import { expandRaidTokens } from "./tokens";
import {requireVaultWeek} from "./vaultExport";
import { readRaidWeek } from "./weekly";
import "server-only";
import {snapshotLoadout} from "../snapshotLoadout";
import { createHash } from "node:crypto";
import { talentSpecThemes } from "@/lib/talentSpecThemes";
import { journalInstanceIcon } from "@/lib/games/wow/assets";
import { getBoss } from "@/lib/lairs";
import { addPlannerItemIcons } from "../gearPlannerMedia";
import { getBattleNetCharacterBySlug, type BattleNetCharacter } from "../battleNetCharacters";
import { getBattleNetSimulationSnapshot, type BattleNetSimulationSnapshot } from "../battleNetCharacterDetails";
import { catalogLoadoutItem, gearSlotCategoryPaths } from "../gearCandidates";
import { currentGearSeason, lookupGearEntities } from "../gearCandidateRepository";
import { requestedFarmRules, farmAccess, farmLootDifficultyMembership } from "./rules";
import { normalizeFarmSettings } from "./settings";
import {publishedJournalLoot} from "./journal";
import { getFarmLoot, type FarmLoot } from "./repository";
import { sourceTargets, sortFarmActivities, type EquippedFarmItem } from "./planner";
import { resolveFarmRewards, farmSourceCoverageComplete } from "./rewards";
import { equippedFarmItemPresentation } from "./presentation";
import { enhanceFarmSet } from "./enhancements";
import { discoverFarmMarket } from "./market";
import { recheckFarmPlans } from "./recheck";
import { measureFarmSets, selectFarmPlans } from "./loadouts";
import {verifyFinalists} from "./finalists";
import {compareEncounters} from "./compare";
import { farmMeasurements, weightedControl } from "./measurement";
import { parseAuctionGearEncounter } from "../auctionGearScenarios";
import { confirmFarmImprovements, type FarmSimulationOption } from "./confirmation";
import type { GearPlanSimulation } from "../auctionGearPlanner";
import { gearPolicyCompiler, nativeGearSimulationMeasurement } from "../gearSimulation";
import type { FarmActivity, FarmProgress, GearFarmInput, GearFarmResult } from "./types";
export async function runGearFarmPlan(input: GearFarmInput, token: string, signal: AbortSignal, progress: (p: FarmProgress) => void,owner?:string,reserveTank?:()=>Promise<void>): Promise<GearFarmResult> {
  signal.throwIfAborted();
  normalizeFarmSettings(input);
  const character = await getBattleNetCharacterBySlug(token, input.locale, input.characterSlug);
  if (!character) throw new Error("character_not_found");
  const armory = await getBattleNetSimulationSnapshot(token, character);
  const inventory=input.importId&&owner?inventoryStore(owner,input.characterSlug).read(input.importId):undefined;
  return runGearFarmFromSnapshot(input, character, armory, token, signal, progress,inventory,owner,reserveTank);
}
/** Internal trusted-snapshot entry point. The HTTP route resolves ownership. */
export async function runGearFarmFromSnapshot(input: GearFarmInput, character: BattleNetCharacter, armory: BattleNetSimulationSnapshot, token: string, signal: AbortSignal, progress: (p: FarmProgress) => void,inventory?:InventoryExport,owner?:string,reserveTank?:()=>Promise<void>): Promise<GearFarmResult> {
  const settings = normalizeFarmSettings(input);
  const season = currentGearSeason();
  if (season.id !== "midnight-season-2") throw new Error("farm_rules_update_required");
  if (armory.profile.id !== character.id || armory.profile.level !== character.level) throw new Error("character_snapshot_changed");
  const raw = armory.equipment.equipped_items as Array<{
    item?: {
      id?: number;
    };
    slot?: {
      type?: string;
    };
    level?: {
      value?: number;
    };
  }>;
  if (!Array.isArray(raw)) throw new Error("equipment_constraints_unverified");
  const equipment: EquippedFarmItem[] = raw.flatMap(e => e.item?.id && e.slot?.type && gearSlotCategoryPaths[e.slot.type] && Number.isInteger(e.level?.value) && e.level!.value! > 0 ? [{
    itemId: e.item.id,
    slotType: e.slot.type,
    itemLevel: e.level!.value!
  }] : []);
  if (equipment.length < 1 || equipment.length !== raw.filter(e => e.slot?.type && gearSlotCategoryPaths[e.slot.type]).length) throw new Error("equipment_constraints_unverified");
  const equippedItemLevel = Number(armory.profile.equipped_item_level);
  if (!Number.isInteger(equippedItemLevel) || equippedItemLevel <= 0) throw new Error("equipment_constraints_unverified");
  const theme = talentSpecThemes.find(t => t.classId === character.playableClass.id && t.specId === armory.activeSpecializationId);
  if (!theme || (settings.combatPolicy && settings.combatPolicy.spec!==theme.slug)) throw new Error("specialization_unresolved");
  if (conflictsWithRetailBuild(settings.combatPolicy, armory.activeTalentLoadout)) throw new Error("character_snapshot_changed");
  if (theme.role==="tank" && !settings.selectedSlots && reserveTank) {
    await reserveTank();
    signal.throwIfAborted();
  }
  const entities = await lookupGearEntities(equipment.map(e => e.itemId), input.locale === "ru" ? "ru_RU" : "en_US",signal,{includeSources:false,auctionCache:true});
  signal.throwIfAborted();
  const loadout = equipment.map(e => {
    const entity = entities.find(i => i.externalId === e.itemId);
    const instance = raw.find(item => item.item?.id === e.itemId && item.slot?.type === e.slotType);
    e.presentation = equippedFarmItemPresentation(instance, entity);
    return entity ? catalogLoadoutItem(entity, e.slotType) : snapshotLoadout(instance);
  });
  // Missing slots are search coordinates only. The baseline and compatibility
  // checks above retain the actual equipped items, including an empty off hand.
  for (const slotType of settings.selectedSlots ?? Object.keys(gearSlotCategoryPaths)) {
    if (!equipment.some(e => e.slotType === slotType)) equipment.push({ slotType, itemId: 0, itemLevel: 0 });
  }
  if(settings.importId&&!inventory)throw new Error("inventory_expired");
  if(inventory)assertInventoryProfile(inventory,character,equipment);
  const personalVault=!!(settings.vault&&inventory?.vault.length);
  const activities: FarmActivity[] = [];
  const lootByActivity = new Map<string, FarmLoot[]>();
  let lootItemsChecked = 0;
  let instancesChecked = 0;
  let sourceSearchLimited = false;
  const rules = personalVault?[]:requestedFarmRules(settings);
  const week = settings.vault ? await readRaidWeek(character,settings.raidDifficulty,token,signal,true) : settings.thisWeek && rules.some(r => r.slug === "venomous-abyss") ? await readRaidWeek(character, settings.raidDifficulty, token, signal) : undefined;
  if(personalVault&&inventory)requireVaultWeek(inventory,week,Date.now());
  const supportsDamage = ["melee", "ranged"].includes(theme.role);
  // Both discoveries use the same validated snapshot and independent sources.
  const marketRead=supportsDamage&&settings.sources==="combined"
    ? discoverFarmMarket(input,settings,equipment,character,armory,token,signal,owner).catch(()=>undefined)
    : undefined;
  // Pool reads across accessible instances. Apply results in the original rule order.
  const sources=rules.map(rule=>{
    const access=farmAccess(rule,character.level,equippedItemLevel);
    if(rule.unsupportedReason||access==="level_locked"||access==="gear_locked")return;
    return getFarmLoot(rule,input.locale,signal).then(source=>({source}),error=>({error}));
  });
  let journalSignal:AbortSignal|undefined;
  for (const [index, rule] of rules.entries()) {
    signal.throwIfAborted();
    progress({
      phase: "sources",
      completed: index,
      total: rules.length
    });
    const activity: FarmActivity = {
      ...rule,
      vault: settings.vault,
      imageUrl: journalInstanceIcon(rule.slug) ?? (rule.slug === "tidebound-grotto" ? getBoss("nymrissa-wavecaller", input.locale)?.portrait : undefined),
      access: farmAccess(rule, character.level, equippedItemLevel),
      targets: [],
      lootItemsChecked: 0,
      variantsUnverified: 0
    };
    // Level/queue failures are shown with a reason, without expensive loot
    // queries or recommendations for content the character cannot enter.
    if (activity.access === "level_locked" || activity.access === "gear_locked") {
      activities.push(activity);
      continue;
    }
    if (rule.unsupportedReason) {
      activity.unsupportedReason = rule.unsupportedReason;
      activities.push(activity);
      continue;
    }
    const loaded=await sources[index]!;
    if("error" in loaded)throw loaded.error;
    let alternate;
    if(!loaded.source.instance && supportsDamage && activity.access==="level_condition_met" && token){
      journalSignal??=AbortSignal.any([signal,AbortSignal.timeout(30000)]);
      if(!journalSignal.aborted){
        alternate=await publishedJournalLoot(rule.name,input.locale,character.region,token,journalSignal)
          .catch(()=>undefined);
        signal.throwIfAborted();
      }
      if(alternate){
        sourceSearchLimited=true;
        activity.lootSource="battle-net-journal";
      }
    }
    const source=alternate??loaded.source;
    instancesChecked += 1;
    if (!source.instance) activity.unsupportedReason = "source_unavailable";
    if (source.instance) {
      activity.name = source.instance.name;
      // Localized name is display-only; English source identity came from the
      // exact published instance lookup, not a fuzzy item-name match.
      activity.instanceEntityId = source.instance.id;
      activity.journalInstanceId = source.instance.externalId;
      activity.imageUrl ??= source.instance.iconUrl;
    }
    const memberships = source.loot.map(loot => ({ loot, membership: farmLootDifficultyMembership(loot.difficultyMask, rule.difficultyId) }));
    const loot = memberships.filter(row => row.membership === "included").map(row => row.loot);
    sourceSearchLimited ||= memberships.some(row => row.membership === "unknown") || !farmSourceCoverageComplete(activity.journalInstanceId, loot);
    activity.bosses = [...new Map(loot.map(l => [l.encounterId, { id: l.encounterId, name: l.encounterName }])).values()];
    let allowed = loot.filter(l => !settings.excludedItems?.includes(l.entity.externalId) && !settings.excludedBosses?.includes(l.encounterId) &&
      !(activity.journalInstanceId === 1320 && week?.killed.includes(l.encounterId)));
    if (activity.journalInstanceId === 1320 && character.level === 90 && !settings.vault) {
      const expanded = await expandRaidTokens(allowed, character.playableClass.id, input.locale, signal);
      allowed = expanded.loot.filter(l => !settings.excludedItems?.includes(l.entity.externalId));
      sourceSearchLimited ||= expanded.incomplete;
    }
    lootByActivity.set(activity.id, allowed);
    activity.lootItemsChecked = new Set(loot.map(l => l.entity.externalId)).size;
    lootItemsChecked += activity.lootItemsChecked;
    activity.targets = sourceTargets({
      selectedSlots: settings.selectedSlots,
      loot: allowed,
      activity,
      equipment,
      loadout,
      context: {
        classId: character.playableClass.id,
        specId: armory.activeSpecializationId,
        characterLevel: character.level,
        raceId: character.playableRace.id,
        faction: character.faction.type,
        anchorItemClassId: -1,
        anchorItemSubclassId: -1,
        season: {
          ...season,
          activityNames: [rule.name]
        }
      }
    });
    activities.push(activity);
  }
  const context={ marks:inventory?.marks,locale:input.locale, settings, activities, lootByActivity, equipment, loadout, character, armory, token, signal, onProgress: progress };
  const rewards = await resolveFarmRewards(context);
  const owned=inventory?await resolveInventory(inventory,context):undefined;
  if(owned) {
    activities.push(owned.activity);
    rewards.options.push(...owned.options);
    rewards.exactVariants+=new Set(owned.options.map(o=>o.variantKey)).size;
    sourceSearchLimited ||= owned.skipped>0||!!owned.limited;
  }
  // Damage simulation only confirms damage specializations. Exact rewards for
  // tanks and healers stay explicitly unmeasured instead of claiming readiness.
  const role = theme.role === "tank" || theme.role === "healer" ? theme.role : undefined;
  if (role) {
    const stats=await readRoleProfile(character,armory.activeSpecializationId,token,signal);
    const profile=stats?.spec===257?{...stats,holy:holyTalents(armory.activeTalentLoadout)}:
      stats?.spec===256?{...stats,grace:hasAtonement(armory.activeTalentLoadout)}:stats;
    for(const option of rewards.options) option.target.roleGain=roleComparison(option.target,role,profile);
  }
  const available = new Set(activities.filter(a=>a.access==="level_condition_met").map(a=>a.id));
  let preview: FarmProgress["preview"];
  const consider = ({target,offer,activityId}: FarmSimulationOption) => {
    const gain = target.roleGain?.model?.percent;
    if (offer || !available.has(activityId) || !gain || gain <= (preview?.gain ?? 0) || !supportsRoleRoute(target)) return;
    preview = {name:target.name, gain, percentOf:role==="tank"?"EHP":"HPS"};
  };
  if (role==="healer") {
    rewards.options.forEach(consider);
    if (preview) progress({phase:"simulating",completed:1,total:1,preview});
  }
  const tankRuns=role==="tank"?await measureTanks(rewards.options,armory,loadout,theme.slug,signal,
    p=>progress(preview ? {...p,preview} : p),owner,consider):{executions:0,cacheHits:0};
  const encounter = parseAuctionGearEncounter(settings);
  const profileFingerprint = createHash("sha256").update(JSON.stringify(["retail",owner??character.accountId,armory])).digest("hex");
  const initialPrecision = settings.mode === "full" ? "auction-finalist" : "auction-candidate";
  // Weights rank the shortlist only. When every option will be simulated
  // there is no selection decision for the extra stat probes to inform.
  const limit=settings.mode==="full"?128:32;
  const compilerScope = (fight: ReturnType<typeof parseAuctionGearEncounter>) => fight.combatPolicy ? [gearPolicyCompiler] : [];
  const createMeasurements = (encounter:ReturnType<typeof parseAuctionGearEncounter>,withoutTier=false, precision=initialPrecision, verifiedEngine="") => farmMeasurements(JSON.stringify([profileFingerprint,withoutTier, theme.slug, encounter, precision, process.env.ROTATION_WORKER_URL, ...compilerScope(encounter)]),
    async (prepared, simSignal): Promise<GearPlanSimulation> => {
      const run=async(weights:boolean)=>{
        const response = await fetch(`${(process.env.ROTATION_WORKER_URL ?? "http://127.0.0.1:58082").replace(/\/$/, "")}/v1/wow/rotation/simulations`, {
          method: "POST", headers: { "Content-Type": "application/json", Accept: "application/json",
            ...(withoutTier?{"X-Gildra-Set-Control":"midnight-season-2"}:{}),
            ...(weights ? { "X-Gildra-Auction-Weights": "1" } : {}) }, cache: "no-store",
          signal: AbortSignal.any([simSignal, AbortSignal.timeout(50_000)]),
          body: JSON.stringify({
            spec: theme.slug, ...encounter, precision,
            actionListMode: encounter.combatPolicy?"gear-policy":"native", talentLoadout: armory.activeTalentLoadout,
            armory: { profile: armory.profile, specializations: armory.specializations, equipment: prepared.equipment },
            ...(prepared.changes.length ? { gearChanges: prepared.changes } : {}),
          }),
        });
        if(withoutTier&&response.headers.get("x-gildra-set-control")!=="midnight-season-2")throw new Error("unverified_set_control");
        if (!response.ok || response.headers.get("x-gildra-engine") !== "simulationcraft") throw new Error("simulation_unavailable");
        return nativeGearSimulationMeasurement(await response.json());
      };
      if (rewards.options.length>limit && !withoutTier && !prepared.changes.length && precision === "auction-candidate")
        return weightedControl(JSON.stringify([profileFingerprint,theme.slug,encounter,process.env.ROTATION_WORKER_URL,...compilerScope(encounter)]),run);
      return run(false);
    },verifiedEngine);
  const measurements=createMeasurements(encounter);
  const preparedByResult=new WeakMap<GearPlanSimulation,Parameters<typeof measurements.simulate>[0]>();
  const simulate:typeof measurements.simulate=async (prepared,child)=>{
    const result=await measurements.simulate(prepared,child);
    preparedByResult.set(result,prepared);
    return result;
  };
  const equipped = new Map(equipment.flatMap(e => e.presentation ? [[e.slotType, { ...e.presentation, slotType: e.slotType }] as const] : []));
  let market: GearFarmResult["market"];
  let marketLimited = false, moreMarket = false;
  if (marketRead) {
    progress({ phase: "market", completed: 0, total: 1 });
    const result=await marketRead;
    signal.throwIfAborted();
    if(result){
      rewards.options.push(...result.options);
      marketLimited = result.limited;
      moreMarket = result.more;
      market = { status: "available", updatedAt: result.updatedAt, variants: result.options.length, measured: 0 };
    } else {
      marketLimited = true;
      market = { status: "unavailable", variants: 0, measured: 0 };
    }
  }
  const confirmation = await confirmFarmImprovements({
    activities, options: supportsDamage ? rewards.options : [], equipment: armory.equipment, loadout,
    specId: armory.activeSpecializationId, characterLevel: character.level, signal, onProgress: progress,
    simulate, weightContext: { spec: theme.slug, equipped },
    concurrency: 2, limit, cached: settings.depth ? measurements.cached : undefined,
  });
  if (market) market.measured = rewards.options.filter(o => o.offer && o.target.deltaDps !== undefined).length;
  const sets = confirmation.baseline ? await measureFarmSets({
    scanProfile: profileFingerprint, options: rewards.options, baseline: confirmation.baseline, settings, loadout, equipment: armory.equipment,
    specId: armory.activeSpecializationId, signal, simulate, progress,
  }) : undefined;
  let enhanced: Awaited<ReturnType<typeof enhanceFarmSet>> | undefined;
  if (settings.enhancementMode === "enhanced" && confirmation.baseline) {
    progress({ phase: "enhancements", completed: 0, total: 12 });
    try {
      enhanced = await enhanceFarmSet({ contenders: sets?.contenders ?? [], settings, baseline: confirmation.baseline,
        simulate, encounter, armory, character, loadout, signal, profileFingerprint, progress });
    } catch {
      signal.throwIfAborted();
      enhanced = { status: "unavailable", simulations: 0, plans: [], checked:0 };
    }
  }
  let pool = [...(sets?.plans ?? []), ...(enhanced?.plans ?? [])];
  let finalStats={executions:0,cacheHits:0};
  // The primary baseline has just pinned this engine. Auxiliary runs can
  // reuse their own scoped baselines, including the 750-iteration control.
  const finalMeasurements=(fight:typeof encounter,withoutTier=false)=>
    createMeasurements(fight,withoutTier,"auction-finalist",confirmation.engine);
  if (initialPrecision==="auction-candidate" && confirmation.baseline && pool.length) {
    const finalRun=finalMeasurements(encounter);
    const checked=await verifyFinalists(pool,settings,confirmation.baseline,preparedByResult,finalRun.simulate,signal);
    pool=checked.pool;
    confirmation.baseline=checked.baseline;
    confirmation.baselineDps=checked.baseline.dps;
    finalStats=finalRun.stats();
  }

  for (const activity of activities) {
    activity.variantsUnverified = new Set(activity.targets.filter(t => t.verification === "scaling_unverified").map(t => t.itemId)).size;
    const rank = (state: typeof activity.targets[number]["verification"]) => ({ simulated: 0, item_level: 1, variant_verified: 2, scaling_unverified: 3, not_upgrade: 4 })[state];
    activity.targets.sort((a, b) => rank(a.verification) - rank(b.verification) || (b.deltaPercent ?? 0) - (a.deltaPercent ?? 0) || a.currentItemLevel - b.currentItemLevel || a.itemId - b.itemId || a.slotType.localeCompare(b.slotType));
  }
  await addPlannerItemIcons([...activities.flatMap(activity => activity.targets.flatMap(target => [target, ...(target.currentItem ? [target.currentItem] : [])])), ...rewards.options.filter(o => o.offer).map(o => o.target)], character.region, token, signal);
  signal.throwIfAborted();
  const verified = pool.some(p=>p.plan.costCopper > 0) ? await recheckFarmPlans(pool,character,token,signal) : undefined;
  if (verified?.removed) marketLimited = true;
  if (market && verified?.updatedAt) market.updatedAt = verified.updatedAt;
  if (market && verified?.unavailable) market.status = "unavailable";
  const valid = verified?.plans ?? pool;
  const ranked = valid.length ? selectFarmPlans(valid,settings) : undefined;
  const extra=ranked?.finalists && confirmation.baseline ? await compareEncounters(ranked.finalists,preparedByResult,confirmation.baseline,
    settings.scenario,scenario=>finalMeasurements(parseAuctionGearEncounter({scenario,combatPolicy:settings.combatPolicy})),signal) : {executions:0,cacheHits:0};
  if(ranked?.finalists&&confirmation.baseline&&character.level===90) {
    const control=finalMeasurements(encounter,true);
    try {
      const id=tierId(await getFarmSeason(signal),character.playableClass.id);
      if(id)await measureTier(id,armory.equipment,confirmation.baseline,ranked.finalists,preparedByResult,control.simulate,signal);
    } catch {signal.throwIfAborted();}
    const probes=control.stats();
    extra.executions+=probes.executions;
    extra.cacheHits+=probes.cacheHits;
  }
  const stats=measurements.stats();
  extra.executions+=finalStats.executions;
  extra.cacheHits+=finalStats.cacheHits;
  sets?.save(ranked?.finalists ?? []);
  if (enhanced?.plans.length && !valid.some(p=>p.plan.consumables?.length)) enhanced.status = "unavailable";
  const replays=new Map<GearPlanSimulation,string>();
  if(confirmation.engine&&token&&!role&&confirmation.baseline){
    // Match persisted farm jobs across an account's renewed Battle.net session.
    const ownerKey=owner??createHash("sha256").update("battle-net:"+token).digest("hex");
    const fingerprint=auctionGearProfileFingerprint(armory);
    for(const measurement of ranked?.finalists?.map(row=>row.measurement)??[confirmation.baseline]){
      const prepared=preparedByResult.get(measurement);
      if(!prepared)continue;
      const id=saveReplay(ownerKey,{source:"farm",characterSlug:input.characterSlug,spec:theme.slug,
        engine:confirmation.engine,fingerprint,encounter,equipment:prepared.equipment,changes:prepared.changes});
      if(id)replays.set(measurement,id);
    }
  }
  const main=ranked?.winner?.measurement??confirmation.baseline;
  const replayId=main&&replays.get(main);
  const alternativeReplays=ranked?.alternatives&&Object.fromEntries(
    Object.entries(ranked.alternatives).map(([key,plan])=>{
      const match=ranked.finalists?.find(row=>row.plan===plan);
      return [key,match&&replays.get(match.measurement)];
    }));
  return {
    ...(replayId?{replayId,alternativeReplays}:{}),
    inventory:owned?{verified:new Set(owned.options.map(o=>o.copy)).size,skipped:owned.skipped,vault:personalVault}:undefined,
    removedPlans: verified?.removed,
    character: {
      name: character.name,
      level: character.level,
      equippedItemLevel,
      specId: armory.activeSpecializationId
    },
    role, week, market, enhancementStatus: enhanced?.status, plan: ranked?.winner?.plan, alternatives:ranked?.alternatives,
    activities: sortFarmActivities(activities),
    ...(confirmation.engine ? { engine: confirmation.engine, baselineDps: confirmation.baselineDps } : {}),
    checkedAt: new Date().toISOString(),
    profileFingerprint,
    settings,
    coverage: {
      moreSets:sets?.limited, checkedSets:sets?.checked,
      executions:tankRuns.executions+stats.executions+extra.executions, cacheHits:tankRuns.cacheHits+stats.cacheHits+extra.cacheHits, moreMarket, enhancedSets: enhanced?.checked, remaining: supportsDamage ? rewards.options.filter(o=>!o.measurement).length : 0, weighted: confirmation.weighted ?? 0,
      instancesChecked,
      lootItemsChecked,
      exactVariants: rewards.exactVariants,
      simulations: tankRuns.executions + tankRuns.cacheHits + extra.executions + extra.cacheHits + confirmation.simulations + (sets?.simulations ?? 0) + (enhanced?.simulations ?? 0), sets: sets?.simulations ?? 0,
      searchLimited: settings.enhancementMode === "enhanced" || marketLimited || Boolean(sets?.limited) || sourceSearchLimited || rewards.searchLimited || confirmation.searchLimited || !supportsDamage ||
        activities.some(activity => activity.targets.some(target => target.verification === "scaling_unverified" || target.verification === "variant_verified")),
      unsupportedSources: activities.filter(activity => activity.unsupportedReason &&
        activity.access !== "level_locked" && activity.access !== "gear_locked").map(activity => activity.id),
    }
  };
}
