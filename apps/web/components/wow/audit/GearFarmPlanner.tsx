"use client";

import {incompatibleTalents,missingGenerator,supportedPolicy} from "@/lib/wow/gear/combatPolicy";
import {farmRotationSwaps} from "@/lib/wow/gear/rotationSwaps";
import {CombatComparison} from "../shared/combat/CombatComparison";
import {CombatEditor,DurationPresets} from "../shared/combat/CombatEditor";
import {parseAuctionGearEncounter} from "@/lib/wow/auctionGearScenarios";
import { AuctionProgress } from "@/components/wow/shared/AuctionProgress";
import { waitLabel } from "@/lib/wow/gearFarm/wait";
import Image from "next/image";
import { AlertTriangle, LoaderCircle, MapPin, Search } from "lucide-react";
import { AtlasButton } from "@gildra/atlas-ui/AtlasButton";
import { AtlasValyroSelect } from "@gildra/atlas-ui/AtlasValyroSelect";
import { useCallback, useEffect, useId, useMemo, useRef, useState, useSyncExternalStore } from "react";
import type { FarmActivity, FarmTarget, GearFarmResult, GearFarmSettings } from "@/lib/wow/gearFarm/types";
import { farmDungeonDifficulties, farmRaidDifficulties, farmMythicKeyBounds } from "@/lib/wow/gearFarm/settings";
import { defaultFarmPreferences, farmPreferencesKey, readFarmPreferences, subscribeFarmPreferences, writeFarmPreferences } from "@/lib/wow/gearFarm/preferences";
import { GearFarmClient, type FarmClientState } from "@/lib/wow/gearFarm/client";
import { auctionGearSlots } from "@/lib/wow/auctionGearSelection";
import { farmJobActive, farmRecoveryUrl, farmScopeKey, parseFarmScope } from "@/lib/wow/gearFarm/recovery";
import { farmCoverageMessage } from "@/lib/wow/gearFarm/coverage";
import type { CharacterAuditSnapshot } from "@/lib/wow/characterAudit";
import type { GearSourceRequest } from "./CharacterEquipment";
import { requestedFarmRules } from "@/lib/wow/gearFarm/rules";
import {FarmResources,expense} from "./FarmResources";
import {replaceImportedBudget} from "@/lib/wow/gearFarm/resources";
import {FarmImport} from "./FarmImport";
import {FarmLibrary} from "./FarmLibrary";
import type {SavedFarm} from "@/lib/wow/gearFarm/library";
import { FarmFilters } from "./FarmFilters";
import { FarmObjective, FarmOptions, FarmRoute } from "./FarmPlan";
import { UpgradeOverview } from "./UpgradeOverview";
import { isConfirmedFarmUpgrade } from "@/lib/wow/gearFarm/recommendations";
import { rankedFarmActivities } from "@/lib/wow/upgradePlan";
import { upgradeSlotName } from "./characterUpgradesCopy";
import { GearPlannerItem } from "./GearPlannerItem";
import styles from "./gearFarmPlanner.module.css";
import tools from "./characterTools.module.css";

const copy = {
  ru: {
    title: "Подземелья и рейды",
    refreshVault:"Хранилище обновилось. Вставьте свежий экспорт /simc и повторите подбор.",
    refreshWeek:"Началась новая неделя. Повторите подбор.",
    recovering: "Проверяем предыдущий подбор…", reconnecting: "Восстанавливаем соединение…", retry: "Подключиться снова", cancelling: "Отменяем…",
    disconnected: "Связь прервалась. Подключитесь снова, чтобы проверить подбор.", changed: "Профиль изменился. Обновите персонажа и повторите подбор.",
    start: "Проверить добычу", searching: "Подбираем…", cancel: "Отменить", cancelled: "Подбор отменён.",
    sources: "Проверяем места добычи…", rewards: "Проверяем добычу", simulating: "Сравниваем с надетым",
    normal: "Обычная", heroic: "Героическая", mythic: "Эпохальная", mythicPlus: "Мифик+", raidFinder: "Поиск рейда", world: "Мировое логово",
    dungeonDifficulty: "Сложность подземелий", raidDifficulty: "Сложность рейдов", keyLevel: "Уровень ключа",
    difficultyUnavailable: "не подтверждены варианты добычи этой сложности", rewardUnavailable: "не подтверждены точные уровни наград",
    sourceUnavailable: "не удалось проверить список добычи", worldUnavailable: "не подтверждены награды логова",
    groupDungeon: "Подземелье", groupRaid: "Рейд", all: "Все", filter: "Показать", requiresLevel: "Уровень", requiresGear: "Ур. предметов",
    recommended: "Рекомендуемый ур. предметов", queueNotMet: "Для поиска группы нужен ур. предметов", moreLoot: "Ещё добыча",
    empty: "Среди проверенных вещей улучшений нет.",
    noCandidates: "Не нашли, что можно пофармить.",
    levelLocked: (level: number, required: number) => `Уровень персонажа — ${level}. Для части выбранных локаций нужен ${required}-й уровень или выше.`,
    unlockUnknown: "Для части подходящей добычи не удалось подтвердить доступ к подземелью.",
    rewardUnknown: "Для части подходящей добычи неизвестен точный уровень предмета.",
    found: "Есть замена", unknown: "Не удалось сравнить вещи.", replaces: "Вместо", current: "Надето",
    genericError: "Не удалось завершить подбор. Попробуйте позже.", session: "Войдите в Battle.net повторно.",
    running: "Предыдущий подбор ещё выполняется.", rateLimit: "Слишком много запусков. Подождите минуту.", expired: "Подбор устарел. Запустите его снова.",
    unavailable: "Подбор сейчас недоступен. Попробуйте позже.", equipmentError: "Не хватает данных о надетых вещах.",
  },
  en: {
    refreshVault:"The Vault has reset. Import a fresh /simc export and run the search again.",
    refreshWeek:"A new week has started. Run the search again.",
    title: "Dungeons and raids",
    recovering: "Checking the previous search…", reconnecting: "Reconnecting…", retry: "Reconnect", cancelling: "Cancelling…",
    disconnected: "Connection interrupted. Reconnect to check the search.", changed: "The profile changed. Refresh the character and search again.",
    start: "Check the loot", searching: "Searching…", cancel: "Cancel", cancelled: "Search cancelled.",
    sources: "Checking loot sources…", rewards: "Checking loot", simulating: "Comparing with equipped gear",
    normal: "Normal", heroic: "Heroic", mythic: "Mythic", mythicPlus: "Mythic+", raidFinder: "Raid Finder", world: "World lair",
    dungeonDifficulty: "Dungeon difficulty", raidDifficulty: "Raid difficulty", keyLevel: "Key level",
    difficultyUnavailable: "loot variants for this difficulty are unverified", rewardUnavailable: "exact reward levels are unverified",
    sourceUnavailable: "the loot list could not be verified", worldUnavailable: "lair rewards are unverified",
    groupDungeon: "Dungeon", groupRaid: "Raid", all: "All", filter: "Show", requiresLevel: "Level", requiresGear: "Item level",
    recommended: "Recommended item level", queueNotMet: "Dungeon Finder needs item level", moreLoot: "More loot",
    empty: "No upgrades among the items checked.",
    noCandidates: "No confirmed gear to farm.",
    levelLocked: (level: number, required: number) => `Your character is level ${level}. Some selected locations require level ${required} or higher.`,
    unlockUnknown: "Access to some dungeons with matching loot could not be verified.",
    rewardUnknown: "The exact item level of some matching loot could not be verified.",
    found: "Upgrade found", unknown: "Could not compare items.", replaces: "Replaces", current: "Equipped",
    genericError: "The search could not finish. Try again later.", session: "Sign in to Battle.net again.",
    running: "Your previous search is still running.", rateLimit: "Too many searches. Wait a minute.", expired: "The search has expired. Start it again.",
    unavailable: "The search is unavailable right now. Try again later.", equipmentError: "Data about your equipped items is incomplete.",
  },
};
type Copy = typeof copy.en;
const subscribeHydration = () => () => {};
function difficultyLabel(difficulty: FarmActivity["difficulty"], c: Copy, keyLevel?: number) {
  if (difficulty === "raid-finder") return c.raidFinder;
  if (difficulty === "mythic-plus") return `${c.mythicPlus}${keyLevel === undefined ? "" : ` +${keyLevel}`}`;
  return c[difficulty];
}
function ActivityIcon({ src }: { src?: string }) {
  const [failed, setFailed] = useState<string | null>(null);
  return <span className={styles.activityIcon} aria-hidden="true">{src && failed !== src ? <Image src={src} alt="" fill sizes="64px" unoptimized onError={() => setFailed(src)} /> : <MapPin />}</span>;
}
function Target({ target, activityName, c, ru }: { target: FarmTarget; activityName: string; c: Copy; ru: boolean }) {
  const number = (n: number) => new Intl.NumberFormat(ru ? "ru-RU" : "en-US", { maximumFractionDigits: 2 }).format(n);
  if (!isConfirmedFarmUpgrade(target)) return null;
  const item = {
    itemId: target.itemId, name: target.name, iconUrl: target.iconUrl, quality: target.quality,
    slotType: target.slotType, source: target.source ?? `${activityName} · ${target.encounterName}`,
    itemLevel: target.itemLevel, requiredLevel: target.requiredLevel, stats: target.stats, statLines: target.statLines,
    weapon: target.weapon, effects: target.effects, effectsVerified: target.effectsVerified,
  };
  return <li className={styles.target} data-farm-verification={target.verification}>
    <div className={styles.targetHeading}>
      <div className={styles.reward}><GearPlannerItem item={item} locale={ru ? "ru" : "en"} verified compact /><span className={styles.rewardMeta}>{upgradeSlotName(target.slotType, ru)} · {target.encounterName}{expense(target,ru) && " · "+expense(target,ru)}</span></div>
      <div className={styles.gain}><strong>+{number(target.deltaPercent)}%</strong><span>+{number(target.deltaDps)} DPS</span></div>
    </div>
    <div className={styles.replacement}><span>{c.replaces}</span>{target.currentItem ? <GearPlannerItem item={target.currentItem} locale={ru ? "ru" : "en"} compact /> : <span>{c.current}: {number(target.currentItemLevel)}</span>}</div>
  </li>;
}
function Activity({ activity, c, ru }: { activity: FarmActivity; c: Copy; ru: boolean }) {
  const key = (target: FarmTarget) => `${target.itemId}:${target.slotType}:${target.encounterId}:${target.catalyst?.itemId}:${target.itemLevel}`;
  const facts = [
    activity.group==="inventory"?activity.name:activity.difficulty === "world" ? c.world : activity.group === "raid" ? c.groupRaid : c.groupDungeon,
    activity.difficulty === "world" ? "" : difficultyLabel(activity.difficulty, c, activity.mythicKeyLevel),
    activity.minLevel !== undefined ? `${c.requiresLevel} ${activity.minLevel}+` : "",
    activity.minItemLevel !== undefined ? `${c.requiresGear} ${activity.minItemLevel}+` : "",
    activity.recommendedItemLevel !== undefined ? `${c.recommended} ${activity.recommendedItemLevel}` : "",
  ].filter(Boolean).join(" · ");
  return <li className={styles.activity} data-farm-access={activity.access} data-farm-group={activity.group}>
    <header className={styles.activityHeader}><ActivityIcon src={activity.imageUrl} /><div><h4>{activity.name}</h4><span>{facts}</span>{activity.queueGearSatisfied === false && activity.queueMinItemLevel !== undefined ? <span className={styles.queue}>{c.queueNotMet} {activity.queueMinItemLevel}</span> : null}</div></header>
    <ul className={styles.targets}>{activity.targets.slice(0, 4).map(target => <Target key={key(target)} target={target} activityName={activity.name} c={c} ru={ru} />)}</ul>
    {activity.targets.length > 4 ? <details className={styles.moreTargets}><summary>{c.moreLoot}: {activity.targets.length - 4}</summary><ul className={styles.targets}>{activity.targets.slice(4).map(target => <Target key={key(target)} target={target} activityName={activity.name} c={c} ru={ru} />)}</ul></details> : null}
  </li>;
}
type GroupFilter = "all" | "dungeon" | "raid";
function FarmOutcome({result, selected, ru, c}: {result: GearFarmResult; selected: readonly string[]; ru: boolean; c: Copy}) {
  const roleGain = result.role && result.activities.some(activity => activity.targets.some(target => target.roleGain && selected.includes(target.slotType)));
  const found = result.role ? roleGain : result.plan?.items.some(item => selected.includes(item.target.slotType)) ||
    rankedFarmActivities(result.activities).some(activity => activity.targets.some(target => selected.includes(target.slotType)));
  const coverageMessage = result.role ? null : farmCoverageMessage(result, ru ? "ru" : "en");
  const unsupported = new Map<string, Set<string>>();
  for (const activity of result.activities) {
    if (!activity.unsupportedReason || activity.access === "level_locked" || activity.access === "gear_locked") continue;
    const reason = ({ difficulty_unverified: c.difficultyUnavailable, reward_sequence_unverified: c.rewardUnavailable,
      source_unavailable: c.sourceUnavailable, world_rewards_unverified: c.worldUnavailable })[activity.unsupportedReason];
    const labels = unsupported.get(reason) ?? new Set<string>();
    labels.add(activity.difficulty === "world" ? c.world : `${activity.group === "raid" ? c.groupRaid : c.groupDungeon}: ${difficultyLabel(activity.difficulty, c, activity.mythicKeyLevel)}`);
    unsupported.set(reason, labels);
  }
  const unavailableMessage = [...unsupported].map(([reason, labels]) => `${[...labels].join(", ")} — ${reason}.`).join(" ");
  const lockedLevels = result.activities.flatMap(activity =>
    activity.access === "level_locked" && activity.minLevel !== undefined && activity.minLevel > result.character.level
      ? [activity.minLevel] : []);
  const hasSelectedTarget = (activity: FarmActivity) => activity.targets.some(target => selected.includes(target.slotType));
  const unlockUnknown = result.activities.some(activity => activity.access === "unlock_unverified" && hasSelectedTarget(activity));
  const rewardUnknown = result.activities.some(activity => activity.access === "level_condition_met" &&
    activity.targets.some(target => selected.includes(target.slotType) && target.verification === "scaling_unverified"));
  const reason = !found && [
    lockedLevels.length > 0 && c.levelLocked(result.character.level, Math.min(...lockedLevels)),
    unlockUnknown && c.unlockUnknown,
    rewardUnknown && c.rewardUnknown,
  ].filter(Boolean).join(" ");
  const unverified = !result.role && result.coverage.simulations < 2;
  const statusMessage = [unavailableMessage, reason, (!reason || !unverified) && coverageMessage].filter(Boolean).join(" ");
  const noCandidates = !result.coverage.exactVariants && !result.coverage.simulations && !unavailableMessage && !result.settings?.vault && !result.inventory;
  const headline = found ? c.found : (noCandidates || (reason && unverified)) ? c.noCandidates : unverified ? c.unknown : c.empty;
  return <div role="status" data-farm-outcome data-farm-unsupported={unavailableMessage ? true : undefined} className={styles.outcome}>
    <strong>{selected.length === 1 && upgradeSlotName(selected[0],ru)+" · "}{headline}</strong>
    {statusMessage && <span>{statusMessage}</span>}
  </div>;
}

function Results({ result, c, ru }: { result: GearFarmResult; c: Copy; ru: boolean }) {
  const recommendations = useMemo(() => rankedFarmActivities(result.activities), [result]);
  const [group, setGroup] = useState<GroupFilter>("all");
  const groups = new Set(recommendations.map(activity => activity.group));
  const shown = group === "all" || !groups.has(group) ? recommendations : recommendations.filter(activity => activity.group === group);
  if (!recommendations.length) return null;
  return <>
    <details className={styles.moreTargets} data-farm-locations>
    <summary>{ru ? "Где добыть вещи" : "Where to get the gear"}</summary>
    {groups.size > 1 ? <div className={styles.filters} role="group" aria-label={c.filter}>
      {(["all", "dungeon", "raid"] as const).map(id => <button key={id} type="button" className={styles.filter} aria-pressed={(groups.has(group as "dungeon" | "raid") ? group : "all") === id} onClick={() => setGroup(id)}>
        {id === "all" ? c.all : id === "raid" ? c.groupRaid : c.groupDungeon}
      </button>)}
    </div> : null}
    <ul className={styles.activities}>{shown.map(activity => <Activity key={activity.id} activity={activity} c={c} ru={ru} />)}</ul>
    </details>
  </>;
}
function ResultsSkeleton() {
  return <div className={styles.skeleton} aria-hidden="true">{[0, 1, 2].map(index => <span key={index}><i /><b /><b /></span>)}</div>;
}

function useWeeklyReset(resetAt?:string) {
  const reset=Date.parse(resetAt??"");
  const subscribe=useCallback((notify:()=>void)=>{
    if(!Number.isFinite(reset))return ()=>{};
    const timer=window.setTimeout(notify,Math.max(0,reset-Date.now()));
    document.addEventListener("visibilitychange",notify);
    window.addEventListener("pageshow",notify);
    return ()=>{
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange",notify);
      window.removeEventListener("pageshow",notify);
    };
  },[reset]);
  return useSyncExternalStore(subscribe,()=>Date.now()>=reset,()=>false);
}

export function GearFarmPlanner({ characterSlug, snapshotKey, localePrefix = "/ru", snapshot, request }: { characterSlug: string; snapshotKey: string; localePrefix?: "" | "/ru"; request?: GearSourceRequest; snapshot?: CharacterAuditSnapshot }) {
  const ru = localePrefix === "/ru", c = copy[ru ? "ru" : "en"], titleId = useId();
  const roleStats = snapshot?.specialization.role === "tank" || snapshot?.specialization.role === "healer";
  const preferenceKey = farmPreferencesKey(characterSlug, snapshotKey);
  const readPreferences = useCallback(() => readFarmPreferences(preferenceKey), [preferenceKey]);
  const rawPreferences = useSyncExternalStore(subscribeFarmPreferences, readPreferences, () => defaultFarmPreferences);
  const preferencesHydrated = useSyncExternalStore(subscribeHydration, () => true, () => false);
  const activeSpec = snapshot?.specialization.slug;
  const settings = useMemo(() => {
    const restored = JSON.parse(rawPreferences) as GearFarmSettings;
    // The fallback snapshot key can survive a specialization change. Keep the
    // encounter and loot filters, but never submit another spec's buttons.
    if (restored.combatPolicy && restored.combatPolicy.spec !== activeSpec) delete restored.combatPolicy;
    return restored;
  }, [rawPreferences, activeSpec]);
  const invalidRotation = !!missingGenerator(settings.combatPolicy) || incompatibleTalents(settings.combatPolicy,undefined,snapshot?.unavailableRotationButtons);
  const [previous,setPrevious] = useState<ReturnType<typeof parseFarmScope>>();
  const [invalidBudget, setInvalidBudget] = useState(false);
  const selected = settings.selectedSlots ?? [];
  const farmScope = useMemo(() => parseFarmScope({ characterSlug, profileKey: snapshotKey, locale: ru ? "ru" : "en", ...settings }), [characterSlug, snapshotKey, ru, settings]);
  useEffect(()=>{
    if (!preferencesHydrated || selected.length) return;
    const controller = new AbortController();
    void fetch(farmRecoveryUrl(farmScope)+"&latest=1",{cache:"no-store",signal:controller.signal})
      .then(async r=>r.ok ? r.json() : null).then(data=>{
        if (!controller.signal.aborted) setPrevious(data?.scope ? parseFarmScope(data.scope) : undefined);
      }).catch(()=>{});
    return ()=>controller.abort();
  },[farmScope,preferencesHydrated,selected.length]);
  const [picked, pick] = useState<{scope:string; key:"cheap"|"fast"|"dps"}>();
  const [opened,setOpened] = useState<SavedFarm>();
  const intent = useRef("");
  const {scenario,fightLengthSeconds,targets}=parseAuctionGearEncounter(settings);
  const changeSettings = (next: GearFarmSettings) => {
    setOpened(undefined);
    pick(undefined);
    intent.current = "";
    writeFarmPreferences(preferenceKey, {...next,depth:undefined});
  };
  const scope = selected.length ? farmScopeKey(farmScope) : "";
  const [state, setState] = useState<FarmClientState & { scope: string }>({ scope, initializing: true });
  const active = useRef<GearFarmClient | null>(null), current = scope && state.scope === scope ? state : undefined;
  useEffect(() => {
    if (!preferencesHydrated || !scope) return;
    const client = new GearFarmClient(farmScope, next => setState({ ...next, scope }));
    active.current = client;
    void client.recover(opened && farmScopeKey(opened.scope)===scope ? opened.id : undefined).then(() => {
      if (active.current === client && intent.current === scope) {
        intent.current = "";
        void client.start();
      }
    });
    return () => { client.detach(); if (active.current === client) active.current = null; };
  }, [farmScope, scope, preferencesHydrated, opened]);
  const running = Boolean(scope) && Boolean(!current || current.initializing || current.starting || current.cancelling || farmJobActive(current.job) && !current.error);
  const canCancel = Boolean(current?.starting || current?.cancelling || current?.pendingRequest || farmJobActive(current?.job));
  const result = current?.job?.status === "completed" ? current.job.result : null;
  const reset = useWeeklyReset(result?.week?.resetAt);
  const original = reset ? null : result;
  const choice = original?.alternatives && picked?.scope === scope ? picked.key : undefined;
  const completed = original && original.alternatives && choice ? {...original,plan:original.alternatives[choice]} : original;
  const search = (next: GearFarmSettings) => {
    if (!!missingGenerator(next.combatPolicy) || incompatibleTalents(next.combatPolicy,undefined,snapshot?.unavailableRotationButtons)) return;
    setOpened(undefined);
    const updated = parseFarmScope({...next,characterSlug,profileKey:snapshotKey,locale:ru?"ru":"en"});
    intent.current = farmScopeKey(updated);
    if (choice) pick({scope:intent.current,key:choice});
    writeFarmPreferences(preferenceKey,next);
  };
  const noSources = !requestedFarmRules(settings).length && !settings.sources && !settings.importId;
  const exclude = (itemId:number) => search({...settings,excludedItems:[...(settings.excludedItems ?? []),itemId]});
  const failure = current?.error || (current?.job?.status === "failed" ? current.job.error || "farm_plan_unavailable" : null);
  const messages: Record<string, string> = { session_expired: c.session, plan_already_running: c.running, plan_rate_limited: c.rateLimit,
    simulation_busy:ru?"Сервис расчёта занят. Повторите поиск через минуту.":"Simulation service is busy. Try again in a minute.",
    vault_week_unverified:ru?"Неделя хранилища не подтверждена. Проверьте свежий экспорт после сброса.":"Vault week unverified. Check your export after reset.",
    inventory_expired:ru?"Импорт устарел. Загрузите /simc заново.":"Import expired. Upload a fresh /simc export.",
    inventory_profile_changed:ru?"Персонаж или надетые вещи не совпадают с экспортом.":"Character or equipped gear differs from the export.",
    plan_not_found: c.expired, plan_request_expired: c.expired, plan_timed_out: c.expired,
    plan_connection_interrupted: c.disconnected, character_snapshot_changed: c.changed, equipment_constraints_unverified: c.equipmentError };
  const progress = current?.job?.progress, phase = progress?.phase;
  const progressLabel = current?.waitingForSpace
    ? (ru ? "Очередь заполнена. Повторим автоматически…" : "Queue full. Retrying automatically…")
    : current?.job?.status === "queued" && current.job.queuePosition
    ? (ru ? "Место в очереди · " : "Queue position · ") + current.job.queuePosition + waitLabel(current.job.waitSeconds,ru)
    : phase === "market" ? (ru ? "Ищем на рынке" : "Checking the market")
    : phase === "sets" ? (ru ? "Сравниваем комплекты" : "Comparing loadouts")
    : phase === "enhancements" ? (ru ? "Подбираем чары и камни" : "Checking enchants and gems")
    : phase === "rewards" ? c.rewards : phase === "simulating" ? c.simulating : c.sources;
  return <section className={`${tools.tool} ${styles.panel}`} aria-label={c.title} aria-busy={running} data-gear-farm>
    <div className={tools.fields}>
      <div className={tools.field}><label htmlFor={`${titleId}-dungeon`}>{c.dungeonDifficulty}</label><AtlasValyroSelect native id={`${titleId}-dungeon`} value={settings.dungeonDifficulty}
        options={farmDungeonDifficulties.filter(d=>!settings.vault || d==="mythic" || d==="mythic-plus").map(value => ({ value, label: difficultyLabel(value, c) }))}
        onValueChange={value => changeSettings({ ...settings, mythicKeyLevel: undefined, dungeonDifficulty: value as GearFarmSettings["dungeonDifficulty"], raidDifficulty: settings.raidDifficulty,
          ...(value === "mythic-plus" ? { mythicKeyLevel: farmMythicKeyBounds.min } : {}) })} /></div>
      <div className={tools.field}><label htmlFor={`${titleId}-raid`}>{c.raidDifficulty}</label><AtlasValyroSelect native id={`${titleId}-raid`} value={settings.raidDifficulty}
        options={farmRaidDifficulties.map(value => ({ value, label: difficultyLabel(value, c) }))}
        onValueChange={value => changeSettings({ ...settings, raidDifficulty: value as GearFarmSettings["raidDifficulty"] })} /></div>
      {settings.dungeonDifficulty === "mythic-plus" ? <div className={tools.field}><label htmlFor={`${titleId}-key`}>{c.keyLevel}</label><AtlasValyroSelect native id={`${titleId}-key`} value={String(settings.mythicKeyLevel)}
        options={Array.from({ length: farmMythicKeyBounds.max - farmMythicKeyBounds.min + 1 }, (_, index) => ({ value: String(index + farmMythicKeyBounds.min), label: `+${index + farmMythicKeyBounds.min}` }))}
        onValueChange={value => changeSettings({ ...settings, mythicKeyLevel: Number(value) })} /></div> : null}
      {roleStats ? <div className={tools.field}>{ru?"Сравнение":"Compare"}<strong>{snapshot.specialization.role==="tank" ? ru?"Выносливость":"Stamina" : ru?"Интеллект":"Intellect"}</strong></div>
        : <FarmObjective settings={settings} ru={ru} change={changeSettings} />}
      <div className={tools.actions}>
        {!selected.length && previous && previous.characterSlug===characterSlug && previous.profileKey===snapshotKey && previous.locale===farmScope.locale &&
          <button type="button" className={tools.quiet} data-farm-last onClick={()=>{
            setInvalidBudget(false);
            writeFarmPreferences(preferenceKey,{...previous,selectedSlots:previous.selectedSlots ?? [...auctionGearSlots]});
          }}>{ru?"Последний подбор":"Last search"}</button>}
        {canCancel ? <button type="button" className={tools.quiet} disabled={current?.cancelling} onClick={() => void active.current?.cancel()}>{current?.cancelling ? c.cancelling : c.cancel}</button> : null}
        <AtlasButton className={tools.findGear} variant="primary" type="button" onClick={() => void (current?.recoverable ? active.current?.recover() : active.current?.start())} disabled={running || invalidRotation || !selected.length || invalidBudget || noSources} icon={running ? <LoaderCircle className={tools.spin} aria-hidden="true" /> : <Search aria-hidden="true" />}>{running ? current?.initializing ? c.recovering : c.searching : current?.recoverable ? c.retry : c.start}</AtlasButton>
      </div>
    </div>
    {running && <div className={tools.status}>
      {current?.job?.status==="running" && !current.cancelling && !current.reconnecting && !current.initializing
        ? <AuctionProgress key={current.job.id} stageKey={phase??"starting"} locale={ru?"ru":"en"} label={progressLabel}
            counted={progress && progress.total>0 ? progress : null}/>
        : <span role="status">{current?.cancelling ? c.cancelling : current?.reconnecting ? c.reconnecting : current?.initializing ? c.recovering : progressLabel}</span>}
    </div>}
    {running && progress?.preview && !current?.cancelling && !current?.reconnecting &&
      <p className={tools.status} data-farm-preview>
        {ru?"Предварительно":"Preliminary"} · {progress.preview.name} · +{progress.preview.gain.toLocaleString(ru?"ru":"en",{maximumSignificantDigits:4})}{progress.preview.percentOf ? "% "+progress.preview.percentOf : " DPS"}
      </p>}
    {failure ? <p role="alert" className={tools.alert}><AlertTriangle aria-hidden="true" />{messages[failure] ?? (failure === "farm_plan_unavailable" ? c.genericError : c.unavailable)}</p> : null}
    {current?.job?.status === "cancelled" ? <p role="status" className={tools.status}>{c.cancelled}</p> : null}
    {!running && !failure && completed && !invalidBudget && <FarmOutcome result={completed} selected={selected} ru={ru} c={c}/>}
    <UpgradeOverview request={request} snapshot={snapshot} selected={selected} disabled={!preferencesHydrated || canCancel} ru={ru} farm={invalidBudget ? null : completed}
      onChange={next => changeSettings({ ...settings, selectedSlots: next.length ? next : undefined })} />
    <FarmOptions roleStats={roleStats} settings={settings} change={changeSettings} ru={ru} invalid={invalidBudget} setInvalid={setInvalidBudget} />
    {!roleStats && <fieldset className={tools.fields} disabled={canCancel}>
      <legend>{ru?"Параметры боя":"Encounter settings"}</legend>
      <DurationPresets ru={ru} value={fightLengthSeconds} set={value=>changeSettings({...settings,fightLengthSeconds:value})}/>
      <label className={tools.field}>{ru?"Длительность, с":"Duration, seconds"}
        <input key={fightLengthSeconds} type="number" min={30} max={600} step={1} required defaultValue={fightLengthSeconds}
          onBlur={e=>{if(e.target.validity.valid)changeSettings({...settings,fightLengthSeconds:e.target.valueAsNumber});
            else e.target.value=String(fightLengthSeconds);}}/></label>
      {scenario==="aoe"&&<label className={tools.field}>{ru?"Цели":"Targets"}
        <AtlasValyroSelect native value={String(targets)} options={Array.from({length:8},(_,i)=>({label:String(i+1),value:String(i+1)}))}
          onValueChange={value=>changeSettings({...settings,targets:Number(value)})}/></label>}
    </fieldset>}
    {supportedPolicy("retail",snapshot?.specialization.slug)&&<CombatEditor unavailable={snapshot?.unavailableRotationButtons} spec={snapshot?.specialization.slug} key={"rotation:"+preferenceKey} edition="retail" signedIn character={characterSlug}
      ru={ru} locked={canCancel} encounter={{scenario,fightLengthSeconds,targets}} combatPolicy={settings.combatPolicy}
      onChange={next=>changeSettings({...settings,...next.encounter,combatPolicy:next.combatPolicy})}/>}
    <FarmImport key={preferenceKey} character={characterSlug} importId={settings.importId} ru={ru} disabled={canCancel}
      change={snapshot=>changeSettings(replaceImportedBudget(JSON.parse(readPreferences()),snapshot))}/>
    <FarmResources settings={settings} change={changeSettings} ru={ru} disabled={canCancel}/>
    <FarmLibrary key={preferenceKey+farmScope.locale} scope={farmScope} disabled={running || canCancel} ru={ru}
      jobId={completed && !invalidBudget ? current?.job?.id : undefined} choice={choice} open={row=>{
        intent.current="";
        setInvalidBudget(false);
        pick(row.choice ? {scope:farmScopeKey(row.scope),key:row.choice} : undefined);
        setOpened({...row});
        writeFarmPreferences(preferenceKey,{...row.scope,selectedSlots:row.scope.selectedSlots ?? [...auctionGearSlots]});
      }}/>
    <FarmFilters settings={settings} ru={ru} change={changeSettings} disabled={canCancel}/>
    {noSources && <span className={tools.status}>{ru?"Выбери локацию":"Select a location"}</span>}
    {supportedPolicy("retail",snapshot?.specialization.slug)&&<CombatComparison slotName={slot=>upgradeSlotName(slot,ru)} edition="retail" ru={ru} result={completed?.baselineDps!==undefined&&completed.settings&&!invalidBudget?{
      jobId:choice?completed.alternativeReplays?.[choice]:completed.replayId,scope:JSON.stringify([completed.profileFingerprint,completed.engine,{...completed.settings,combatPolicy:undefined,scenario:undefined,
        fightLengthSeconds:undefined,targets:undefined},choice]),market:completed.market?.updatedAt,policy:completed.settings.combatPolicy,
      encounter:parseAuctionGearEncounter({...completed.settings,combatPolicy:undefined}),baseline:completed.baselineDps,
      dps:completed.plan?.dps??completed.baselineDps,cost:completed.plan?.costCopper??0,
      margin:completed.plan?completed.baselineDps*completed.plan.marginPercent/100:undefined,
      confidence:95,changes:farmRotationSwaps(completed.plan)
    }:undefined}/>}
    {completed?.inventory && <span className={tools.status}>{ru?"Импорт проверен":"Verified import"} · {completed.inventory.verified} / {ru?"Пропущено":"Skipped"} · {completed.inventory.skipped}</span>}
    {reset && <span role="status" data-week-reset className={tools.status}>{result?.inventory?.vault
      ? c.refreshVault : c.refreshWeek}</span>}
    {!reset && settings.vault && !completed?.inventory?.vault && <span className={tools.status}>{ru?"Один возможный предмет. Содержимое личного хранилища неизвестно.":"One possible reward. Your personal Vault contents are unknown."}</span>}
    {completed?.week&&settings.vault&&<span className={tools.status}>{completed.week.resetAt?
      (ru?"Сброс хранилища":"Vault reset")+" · "+new Date(completed.week.resetAt).toLocaleString(ru?"ru":"en"):
      ru?"Сброс не подтверждён":"Reset unverified"}</span>}
    {completed?.week && !settings.vault && <span className={tools.status}>{completed.week.resetAt
      ? (ru?"Убито в рейде за неделю":"Raid kills this week")+" · "+completed.week.killed.length+" · "+(ru?"Сброс ":"Reset ")+new Date(completed.week.resetAt).toLocaleString(ru?"ru":"en")
      : ru?"История убийств недоступна. Боссы не скрыты.":"Kill history unavailable. All selected bosses are included."}</span>}
    {running ? <ResultsSkeleton /> : null}
    {completed && !invalidBudget && <>
      <div className={styles.step}>
        <span className={tools.status}>{(ru?"Проверено ":"Checked ")+new Date(completed.checkedAt).toLocaleString(ru?"ru":"en",{dateStyle:"short",timeStyle:"short"})}
          {completed.coverage.cacheHits ? (ru?" · Из сохранённых ":" · Reused ")+completed.coverage.cacheHits : ""}
          {!!completed.coverage.checkedSets && <span data-checked-sets>{(ru?" · Комплектов проверено ":" · Sets checked ")+completed.coverage.checkedSets}</span>}</span>
        {!completed.role && completed.coverage.searchLimited && !!(completed.coverage.remaining || completed.coverage.moreMarket || completed.coverage.moreSets) &&
          <button type="button" className={styles.filter} data-farm-continue onClick={()=>search({...settings,depth:(settings.depth ?? 0)+1})}>
            {completed.coverage.moreSets && !completed.coverage.remaining && !completed.coverage.moreMarket
              ? (ru?"Проверить ещё комплекты":"Check more sets") : (ru?"Продолжить поиск":"Continue search")}
            {completed.coverage.remaining ? (ru?" · Осталось замен ":" · Swaps left ")+completed.coverage.remaining : ""}</button>}
      </div>
      {completed.alternatives && <div className={styles.filters} role="group" aria-label={ru?"Варианты комплекта":"Loadout options"}>
        {(["cheap","fast","dps"] as const).map(key=><button type="button" className={styles.filter} key={key} data-farm-choice={key}
          aria-pressed={choice ? choice===key : key==="dps" && settings.objective==="dps"}
          onClick={()=>pick({key,scope})}>{({cheap:ru?"Дешевле":"Cheapest",fast:ru?"Меньше локаций":"Fewest stops",dps:ru?"Макс. DPS":"Max DPS"})[key]}</button>)}
      </div>}
      <FarmRoute profile={preferenceKey} result={completed} ru={ru} exclude={(settings.excludedItems?.length ?? 0)<48 ? exclude : undefined} choice={choice}/>
    </>}
    {completed && !completed.role && !invalidBudget ? <Results result={completed} c={c} ru={ru} /> : null}
  </section>;
}
