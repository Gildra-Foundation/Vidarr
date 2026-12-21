import "server-only";
import { withAuctionGearDisplay } from "./auctionGearResult";
import { createAuctionGearDiagnostics, logAuctionGearDiagnostics } from "./auctionGearDiagnostics";
import { randomUUID } from "node:crypto";
import type { AuctionPlanProgress } from "./auctionGearPlanner";
import type { AuctionGearRunInput, AuctionGearRunResult, AuctionGearAssemblySelection } from "./auctionGearRunner";
import { auctionMeasurementContract, auctionPersistenceEnabled, listAuctionStateHeaders, readAuctionState, removeAuctionState, writeAuctionState } from "./auctionGearPersistence";
import { parseAuctionGearEncounter, parseAuctionGearCompareScenarios } from "./auctionGearScenarios";
import { auctionGearSlots, parseAuctionGearSlots } from "./auctionGearSelection";
import { parseAuctionGearEnhancementMode } from "./auctionGearEnhancementMode";
export type AuctionGearJob = {
  id: string;
  /** Runtime publication identity. Recreated after process recovery. */
  revision?: string;
  status: "queued" | "running" | "completed" | "failed" | "cancelled";
  progress: AuctionPlanProgress | null;
  result: AuctionGearRunResult | null;
  error: string | null;
  scope?: { characterSlug: string; locale: "en" | "ru" };
  searchId?: string;
  /** Safe intent kind for recovery across tabs; no private work payload. */
  mode?: "search" | "assembly";
  /** Server owns every continuation of this full calculation. */
  runMode?: "full";
};
export type AuctionGearWork = ({ action: "search"; input: AuctionGearRunInput }
  | { action: "resume"; searchId: string }
  | { action: "assemble"; searchId: string; selection: AuctionGearAssemblySelection }) & { runMode?: "full" };
/** Form fields copied only from validated, server-owned work or context. */
export type AuctionGearFormIntent = AuctionGearRunInput & {
  objective: "value" | "dps";
  selectedSlots: ReturnType<typeof parseAuctionGearSlots>;
};
export type AuctionGearActiveRecovery = { activeJob: AuctionGearJob | null; formIntent: AuctionGearFormIntent | null };
export type AuctionGearTask = (signal: AbortSignal, progress: (p: AuctionPlanProgress) => void,
  hooks: { searchCreated: (searchId: string) => void; publishResult: (result: AuctionGearRunResult) => void; continueWith: (task: AuctionGearTask) => void }) => Promise<AuctionGearRunResult>;
type Job = AuctionGearJob & {
  owner: string;
  /** Private idempotency identity; never include these fields in view(). */
  clientRequestId?: string;
  requestFingerprint?: string;
  controller: AbortController;
  task?: AuctionGearTask;
  work?: AuctionGearWork;
  onSettled?: () => void;
  expires: number;
  createdAt: number;
  continuation: boolean;
  cancelledBeforeAcceptance?: boolean;
  recency: number;
  lazy?: boolean;
  recoverable?: boolean;
  /** Memory cancellation is immediate; a public ACK still requires its write. */
  cancellationPending?: boolean;
  resultMeasurementContract?: string;
};
type Starts = { searches: number[]; continuations: number[]; cancellations?: number[] };
const state = globalThis as typeof globalThis & {
  __gildraAuctionJobs?: Map<string, Job>;
  __gildraAuctionQueue?: string[];
  __gildraAuctionRunning?: boolean;
  __gildraAuctionStarts?: Map<string, Starts>;
  __gildraAuctionJobsRestored?: boolean;
  __gildraAuctionJobRecency?: number;
  __gildraAuctionJobRevisions?: WeakMap<Job, string>;
  __gildraAuctionJobWaiters?: Map<Job, Set<(error?: Error) => void>>;
  __gildraAuctionJobWaiterCount?: number;
  __gildraAuctionJobNotifications?: WeakMap<Job, ReturnType<typeof setImmediate>>;
};
const jobs = state.__gildraAuctionJobs ??= new Map<string, Job>(),
  queue = state.__gildraAuctionQueue ??= [],
  starts = state.__gildraAuctionStarts ??= new Map<string, Starts>();
type StoredJob = Omit<Job, "task" | "controller" | "onSettled" | "lazy" | "recoverable" | "cancellationPending" | "revision">;
type JobMetadata = Omit<StoredJob, "result" | "progress" | "work"> & { hasWork: boolean };
const revisions = state.__gildraAuctionJobRevisions ??= new WeakMap<Job, string>();
const waiters = state.__gildraAuctionJobWaiters ??= new Map<Job, Set<(error?: Error) => void>>();
const notifications = state.__gildraAuctionJobNotifications ??= new WeakMap<Job, ReturnType<typeof setImmediate>>();
// A migrated manual assembly needs one search/bootstrap turn before its normal
// assembly turn. This is runtime-only permission granted on owned recovery.
const recoveryContinuations = new WeakSet<Job>();
const jobWaitMs = 5_000, jobWaitLimit = 8, totalWaitLimit = 256;
function jobRevision(j: Job) {
  let revision = revisions.get(j);
  if (!revision) { revision = randomUUID(); revisions.set(j, revision); }
  return revision;
}
function clearJobNotification(j: Job) {
  const pending = notifications.get(j);
  if (pending) { clearImmediate(pending); notifications.delete(j); }
}
function notifyJobWaiters(j: Job, error?: Error) {
  clearJobNotification(j);
  for (const finish of [...(waiters.get(j) ?? [])]) finish(error);
}
/** Only call after the corresponding public change has passed its durable write. */
function publishedJobChange(j: Job) {
  revisions.set(j, randomUUID());
  if (j.status === "cancelled" || j.status === "failed") { notifyJobWaiters(j); return; }
  if (!waiters.get(j)?.size || notifications.has(j)) return;
  // Coalesce publications and completion in the same event-loop turn. This
  // preserves the first useful result on the next turn without sending the
  // same full result once as running and again as completed across microtasks.
  notifications.set(j, setImmediate(() => {
    notifications.delete(j);
    notifyJobWaiters(j);
  }));
}
const lastPersisted = new WeakMap<Job, number>();
const diagnostics = new WeakMap<Job, { queued: number; metrics: ReturnType<typeof createAuctionGearDiagnostics> }>();
/** Internal diagnostics only; task includes upstream I/O and is NOT compute time. */
export function getAuctionGearJobDiagnostics(owner: string, id: string) {
  const job = jobs.get(id);
  return job?.owner === owner ? diagnostics.get(job)?.metrics.snapshot() ?? null : null;
}
function nextRecency() { return state.__gildraAuctionJobRecency = (state.__gildraAuctionJobRecency ?? 0) + 1; }
function copyWork(work: AuctionGearWork | undefined): AuctionGearWork | undefined {
  if (!work) return;
  if (typeof work !== "object" || !["search", "resume", "assemble"].includes(work.action)) throw new Error("invalid_plan_request");
  if (work.runMode !== undefined && work.runMode !== "full") throw new Error("invalid_plan_request");
  const execution = work.runMode ? { runMode: work.runMode } : {};
  if (work.action === "search") {
    if (!work.input || typeof work.input !== "object") throw new Error("invalid_plan_request");
    const { characterSlug, budgetCopper, scenario, objective, locale, selectedSlots } = work.input;
    const enhancementMode = parseAuctionGearEnhancementMode(work.input.enhancementMode);
    if (typeof characterSlug !== "string" || !characterSlug || characterSlug.length > 180 ||
        !Number.isSafeInteger(budgetCopper) || budgetCopper < 0 || budgetCopper > 999_999_999_999 ||
        !["single-target", "aoe", "execute"].includes(scenario) || objective !== undefined && objective !== "value" && objective !== "dps" || !["en", "ru"].includes(locale)) throw new Error("invalid_plan_request");
    const custom = work.input as AuctionGearRunInput & { fightLengthSeconds?: number; targets?: number };
    const encounter = parseAuctionGearEncounter(custom);
    const compareScenarios = parseAuctionGearCompareScenarios(work.input.compareScenarios);
    return { ...execution, action: "search", input: { characterSlug, budgetCopper, scenario, locale,
      ...(work.input.enhancementMode !== undefined ? { enhancementMode } : {}),
      ...(work.input.compareScenarios !== undefined ? { compareScenarios } : {}),
      ...(encounter.combatPolicy ? {combatPolicy:encounter.combatPolicy} : {}),
      ...(custom.fightLengthSeconds !== undefined ? { fightLengthSeconds: encounter.fightLengthSeconds } : {}),
      ...(custom.targets !== undefined ? { targets: encounter.targets } : {}), ...(objective ? { objective } : {}),
      ...(selectedSlots !== undefined ? { selectedSlots: parseAuctionGearSlots(selectedSlots) } : {}) } };
  }
  if (typeof work.searchId !== "string" || !work.searchId || work.searchId.length > 100) throw new Error("invalid_plan_request");
  if (work.action === "resume") return { ...execution, action: "resume", searchId: work.searchId };
  const selection = work.selection;
  const ids = Array.isArray(selection) ? selection : selection?.excludedOptionIds;
  if (selection !== undefined && (!Array.isArray(ids) || ids.length > 20000 || new Set(ids).size !== ids.length ||
      ids.some(id => typeof id !== "string" || !id || id.length > 180))) throw new Error("invalid_plan_request");
  const variants = !Array.isArray(selection) ? selection?.excludedVariantKeys : undefined;
  if (variants !== undefined && (!Array.isArray(variants) || variants.length > 20000 || new Set(variants).size !== variants.length || variants.some(key => typeof key !== "string" || !key || key.length > 240))) throw new Error("invalid_plan_request");
  return { ...execution, action: "assemble", searchId: work.searchId, selection: Array.isArray(selection) ? [...selection]
    : selection ? { excludedOptionIds: [...selection.excludedOptionIds], ...(variants ? { excludedVariantKeys: [...variants] } : {}) } : undefined };
}
export function auctionGearFormIntent(input: AuctionGearRunInput | undefined, scope: AuctionGearJob["scope"]): AuctionGearFormIntent | null {
  if (!input || !scope || input.characterSlug !== scope.characterSlug || input.locale !== scope.locale) return null;
  try {
    const copied = copyWork({ action: "search", input });
    if (!copied || copied.action !== "search") return null;
    return { ...copied.input, objective: copied.input.objective ?? "dps",
      selectedSlots: copied.input.selectedSlots ?? [...auctionGearSlots] };
  } catch { return null; }
}
function metadata(j: Job): JobMetadata {
  return { id: j.id, owner: j.owner, status: j.status, error: j.error, scope: j.scope, searchId: j.searchId,
    expires: j.expires, createdAt: j.createdAt, continuation: j.continuation, recency: j.recency,
    clientRequestId: j.clientRequestId, requestFingerprint: j.requestFingerprint,
    cancelledBeforeAcceptance: j.cancelledBeforeAcceptance, hasWork: Boolean(j.work ?? j.recoverable), mode: j.mode,
    resultMeasurementContract: j.resultMeasurementContract, runMode: j.runMode };
}
function hydrate(j: Job) {
  if (!j.lazy) return true;
  const record = readAuctionState<StoredJob, JobMetadata>("job", j.id), data = record?.data;
  if (!record || !data || data.id !== j.id || data.owner !== j.owner || data.expires !== record.expiresAt ||
      data.clientRequestId !== j.clientRequestId || data.requestFingerprint !== j.requestFingerprint || data.recency !== j.recency ||
      data.resultMeasurementContract !== j.resultMeasurementContract) {
    removeAuctionState("job", j.id); jobs.delete(j.id); notifyJobWaiters(j); return false;
  }
  try { j.work = copyWork(data.work); }
  catch { removeAuctionState("job", j.id); jobs.delete(j.id); notifyJobWaiters(j); return false; }
  if (j.work?.runMode !== j.runMode) { removeAuctionState("job", j.id); jobs.delete(j.id); notifyJobWaiters(j); return false; }
  j.recoverable = Boolean(j.work);
  const legacyResult = data.resultMeasurementContract !== auctionMeasurementContract;
  const priorStage = data.result?.kind === "assembly" ? data.result.enhancementOptimization : undefined;
  const parkedOldDomain = j.status === "queued" && priorStage?.traversal === "exhaustive" && !priorStage.includesOwnedEquipment;
  j.result = legacyResult || parkedOldDomain ? null : data.result;
  j.progress = parkedOldDomain ? null : data.progress;
  j.lazy = false;
  if (data.status === "completed" && legacyResult) { j.status = "failed"; j.error = "simulation_version_changed"; }
  return true;
}
function persist(j: Job, replaceId?: string) {
  if (!hydrate(j)) throw new Error("auction_storage_unavailable");
  writeAuctionState("job", j.id, j.expires, { ...publicData(j, false), owner: j.owner, expires: j.expires,
    createdAt: j.createdAt, continuation: j.continuation, work: j.work,
    clientRequestId: j.clientRequestId, requestFingerprint: j.requestFingerprint,
    cancelledBeforeAcceptance: j.cancelledBeforeAcceptance, recency: j.recency,
    resultMeasurementContract: j.resultMeasurementContract } satisfies StoredJob,
  { replaceId, metadata: metadata(j) });
  delete j.cancellationPending;
  lastPersisted.set(j, Date.now());
}
function restore() {
  if (state.__gildraAuctionJobsRestored || !auctionPersistenceEnabled()) return;
  for (const record of listAuctionStateHeaders<JobMetadata>("job").reverse()) {
    const data = record.metadata;
    if (!data || data.id !== record.id || typeof data.owner !== "string" || !data.owner || data.expires !== record.expiresAt ||
        !["queued", "running", "completed", "failed", "cancelled"].includes(data.status) || !Number.isFinite(data.createdAt) ||
        !Number.isSafeInteger(data.recency) || data.recency <= 0) {
      removeAuctionState("job", record.id); continue;
    }
    const interrupted = data.status === "queued" || data.status === "running";
    const legacyResult = data.status === "completed" && data.resultMeasurementContract !== auctionMeasurementContract;
    const j: Job = { ...data, result: null, progress: null, controller: new AbortController(), lazy: true, recoverable: data.hasWork,
      ...(interrupted ? { status: data.hasWork ? "queued" : "failed", error: data.hasWork ? null : "plan_interrupted" } : {}),
      ...(legacyResult ? { status: "failed", error: "simulation_version_changed" } : {}) };
    state.__gildraAuctionJobRecency = Math.max(state.__gildraAuctionJobRecency ?? 0, data.recency);
    jobs.set(j.id, j);
    if (j.createdAt > Date.now() - 60_000) {
      const history = starts.get(j.owner) ?? { searches: [], continuations: [] };
      if (j.cancelledBeforeAcceptance) (history.cancellations ??= []).push(j.createdAt);
      else history[j.continuation ? "continuations" : "searches"].push(j.createdAt);
      starts.set(j.owner, history);
    }
  }
  state.__gildraAuctionJobsRestored = true;
}
function settle(j: Job) {
  const callback = j.onSettled;
  delete j.onSettled;
  callback?.();
}
/** Protected cancellation ACKs and active work are never replaceable. */
function availableReplacement() {
  if (jobs.size < 200) return;
  const replaced = [...jobs].find(([, j]) => !j.cancelledBeforeAcceptance && !["queued", "running"].includes(j.status));
  if (!replaced) throw new Error("plan_queue_full");
  return replaced;
}
function retainJob(j: Job, replaced: [string, Job] | undefined) {
  persist(j, replaced?.[0]);
  if (replaced) {
    try { removeAuctionState("job", replaced[0]); }
    catch (error) { removeAuctionState("job", j.id); throw error; }
    jobs.delete(replaced[0]);
    notifyJobWaiters(replaced[1]);
  }
  jobs.set(j.id, j);
}
function view(j: Job): AuctionGearJob {
  // GET and nonce replay must not turn a failed DELETE write into a false ACK.
  if (j.cancellationPending) {
    j.error = "cancelled";
    try { persist(j); } catch (error) { notifyJobWaiters(j, new Error("auction_storage_unavailable")); throw error; }
    publishedJobChange(j);
  }
  return publicData(j);
}
function publicData(j: Job, includeRevision = true): AuctionGearJob {
  return {
    id: j.id,
    ...(includeRevision ? { revision: jobRevision(j) } : {}),
    status: j.status,
    progress: j.progress,
    result: includeRevision && j.result?.kind === "assembly" && j.result.comparison && j.result.purchases
      ? withAuctionGearDisplay(j.result) : j.result,
    error: j.error,
    ...(j.scope ? { scope: { ...j.scope } } : {}),
    ...(j.searchId ? { searchId: j.searchId } : {}),
    ...(j.mode ? { mode: j.mode } : {}),
    ...(j.runMode ? { runMode: j.runMode } : {}),
  };
}
function cleanup() {
  restore();
  const now = Date.now();
  for (const [id, j] of jobs) if (j.expires < now) {
    j.controller.abort();
    if (j.status === "queued") settle(j);
    removeAuctionState("job", id);
    jobs.delete(id);
    notifyJobWaiters(j);
  }
  for (const [owner, history] of starts) {
    history.searches = history.searches.filter(time => time > now - 60_000);
    history.continuations = history.continuations.filter(time => time > now - 60_000);
    history.cancellations = history.cancellations?.filter(time => time > now - 60_000);
    if (!history.searches.length && !history.continuations.length && !history.cancellations?.length) starts.delete(owner);
  }
  // Cancelled and expired jobs must not occupy capacity while another
  // character's simulation keeps the queue waiting.
  for (let index = queue.length - 1; index >= 0; index--) {
    if (jobs.get(queue[index])?.status !== "queued") queue.splice(index, 1);
  }
}
const fullJobLifetimeMs = 6 * 60 * 60_000;
const activeExpiry = (job: Job) => job.runMode === "full" ? job.createdAt + fullJobLifetimeMs : Date.now() + 30 * 60_000;
async function drain() {
  if (state.__gildraAuctionRunning) return;
  state.__gildraAuctionRunning = true;
  try {
    while (queue.length) {
      const j = jobs.get(queue.shift()!);
      if (!j || j.status !== "queued") continue;
      j.status = "running";
      const timing = diagnostics.get(j);
      let nextTask: AuctionGearTask | undefined;
      let requeued = false;
      const taskStarted = performance.now();
      timing?.metrics.duration("queue", taskStarted - timing.queued);
      try {
        persist(j);
        publishedJobChange(j);
        const remaining = j.runMode === "full" ? j.createdAt + fullJobLifetimeMs - Date.now() : 10 * 60_000;
        if (remaining <= 0) throw new Error("plan_timeout");
        const signal = AbortSignal.any([j.controller.signal, AbortSignal.timeout(Math.min(10 * 60_000, remaining))]);
        const result = await j.task!(signal, p => {
          if (!signal.aborted && jobs.get(j.id) === j && j.status === "running") {
            j.progress = p;
            j.expires = activeExpiry(j);
            if (Date.now() - (lastPersisted.get(j) ?? 0) >= 30_000) persist(j);
          }
        }, { continueWith: task => {
          signal.throwIfAborted();
          if (j.runMode !== "full" && !recoveryContinuations.delete(j) || nextTask) throw new Error("invalid_plan_request");
          nextTask = task;
        }, publishResult: result => {
          signal.throwIfAborted();
          if (jobs.get(j.id) !== j || j.status !== "running") return;
          if (j.searchId && j.searchId !== result.searchId) throw new Error("invalid_plan_request");
          const previous = { searchId: j.searchId, result: j.result, resultMeasurementContract: j.resultMeasurementContract, mode: j.mode };
          // The task may continue mutating its search data after publication.
          // A poll holding this revision must always refer to the same snapshot.
          j.result = structuredClone(result); j.searchId = result.searchId;
          if (j.runMode === "full") j.mode = result.kind;
          j.resultMeasurementContract = auctionMeasurementContract; j.expires = activeExpiry(j);
          try { persist(j); } catch (error) { Object.assign(j, previous); throw error; }
          publishedJobChange(j);
        }, searchCreated: searchId => {
          signal.throwIfAborted(); j.searchId = searchId; persist(j);
        } });
        signal.throwIfAborted();
        if (jobs.get(j.id) !== j || j.status !== "running") continue;
        const previous = { searchId: j.searchId, result: j.result, resultMeasurementContract: j.resultMeasurementContract, mode: j.mode };
        j.result = nextTask ? structuredClone(result) : result;
        if (j.runMode === "full") j.mode = result.kind;
        j.resultMeasurementContract = auctionMeasurementContract;
        j.searchId = result.searchId;
        j.status = nextTask ? "queued" : "completed";
        j.expires = nextTask ? activeExpiry(j) : Date.now() + 30 * 60_000;
        try { persist(j); } catch (error) { Object.assign(j, previous); throw error; }
        if (nextTask) {
          // Preserve the owned job and reservation while giving the next
          // character a turn at the same bounded simulation capacity.
          j.task = nextTask;
          queue.push(j.id);
          if (timing) timing.queued = performance.now();
          requeued = true;
        }
        publishedJobChange(j);
      } catch (error) {
        // Expired work must never recreate its deleted durable job record.
        if (jobs.get(j.id) !== j) continue;
        timing?.metrics.failure(j.controller.signal.aborted ? j.controller.signal.reason : error);
        j.status = j.controller.signal.aborted ? "cancelled" : "failed";
        // Only fixed internal identifiers reach clients, never upstream URLs or tokens.
        const message = error instanceof Error && error.name === "TimeoutError" ? "plan_timeout" : error instanceof Error ? error.message : "";
        j.error = /^[a-z_]{3,80}$/.test(message) ? message : "auction_plan_unavailable";
        j.expires = Date.now() + 30 * 60_000;
        try { persist(j); publishedJobChange(j); }
        catch { j.error = "auction_storage_unavailable"; notifyJobWaiters(j, new Error("auction_storage_unavailable")); }
      } finally {
        timing?.metrics.duration("task", performance.now() - taskStarted);
        if (!requeued) {
          if (timing) logAuctionGearDiagnostics(timing.metrics.snapshot(), "job");
          delete j.task;
          settle(j);
        }
      }
      if (requeued) await new Promise<void>(resolve => setImmediate(resolve));
    }
  } finally {
    state.__gildraAuctionRunning = false;
  }
}
export function enqueueAuctionGearJob(owner: string, task: AuctionGearTask, options: {
  continuation?: boolean;
  scope?: AuctionGearJob["scope"];
  searchId?: string;
  clientRequestId?: string;
  requestFingerprint?: string;
  onSettled?: () => void;
  work?: AuctionGearWork;
  beforeAcceptance?: () => void;
} = {}) {
  cleanup();
  if (options.clientRequestId !== undefined || options.requestFingerprint !== undefined) {
    if (!validAuctionGearClientRequestId(options.clientRequestId) || !/^[a-f0-9]{64}$/.test(options.requestFingerprint ?? "") ||
        !options.scope?.characterSlug || !["en", "ru"].includes(options.scope.locale)) throw new Error("invalid_plan_request");
    // An accepted request remains recoverable even if its response was lost,
    // the queue filled, or this owner has since exhausted the search quota.
    const existing = replayAuctionGearJob(owner, options.clientRequestId, options.requestFingerprint!);
    if (existing) { options.onSettled?.(); return existing; }
  }
  if ([...jobs.values()].some(j => j.owner === owner && (j.status === "queued" || j.status === "running"))) throw new Error("plan_already_running");
  if (queue.length >= 8) throw new Error("plan_queue_full");
  const history = starts.get(owner) ?? { searches: [], continuations: [] };
  const kind = options.continuation ? "continuations" : "searches";
  if (history[kind].length >= (options.continuation ? 60 : 3)) throw new Error("plan_rate_limited");
  // Bound retained results as well as active work.
  const replaced = availableReplacement();
  const j: Job = {
    id: randomUUID(),
    owner,
    task,
    ...(options.work ? { work: copyWork(options.work) } : {}),
    ...(options.work?.runMode ? { runMode: options.work.runMode } : {}),
    ...(options.work ? { mode: options.work.action === "assemble" ? "assembly" as const : "search" as const } : {}),
    ...(options.onSettled ? { onSettled: options.onSettled } : {}),
    controller: new AbortController(),
    expires: Date.now() + (options.work?.runMode === "full" ? fullJobLifetimeMs : 30 * 60_000),
    createdAt: Date.now(), continuation: Boolean(options.continuation),
    recency: nextRecency(),
    status: "queued",
    progress: null,
    result: null,
    error: null,
    ...(options.scope ? { scope: { ...options.scope } } : {}),
    ...(options.searchId ? { searchId: options.searchId } : {}),
    ...(options.clientRequestId ? { clientRequestId: options.clientRequestId, requestFingerprint: options.requestFingerprint } : {}),
  };
  options.beforeAcceptance?.();
  retainJob(j, replaced);
  history[kind].push(Date.now());
  starts.set(owner, history);
  diagnostics.set(j, { queued: performance.now(), metrics: createAuctionGearDiagnostics() });
  queue.push(j.id);
  const result = view(j);
  void drain();
  return result;
}
export function getAuctionGearJob(owner: string, id: string) {
  cleanup();
  const j = jobs.get(id);
  return j?.owner === owner && hydrate(j) ? view(j) : null;
}
export function validAuctionGearJobRevision(value: unknown): value is string {
  return typeof value === "string" && /^[A-Za-z0-9_-]{16,100}$/.test(value);
}
/** Bounded notification wait, scoped to the authenticated owner. Disconnecting
 * removes only this listener; the independently owned server task continues. */
export async function waitForAuctionGearJob(owner: string, id: string, after: string, signal: AbortSignal): Promise<AuctionGearJob | null> {
  signal.throwIfAborted();
  const current = getAuctionGearJob(owner, id);
  const active = (job: AuctionGearJob | null) => job?.status === "queued" || job?.status === "running";
  if (!current || !active(current) || current.revision !== after) return current;
  const job = jobs.get(id)!;
  if ((waiters.get(job)?.size ?? 0) >= jobWaitLimit || (state.__gildraAuctionJobWaiterCount ?? 0) >= totalWaitLimit) throw new Error("plan_wait_limit");
  return new Promise((resolve, reject) => {
    let settled = false;
    const listeners = waiters.get(job) ?? new Set<(error?: Error) => void>();
    const finish = (error?: unknown) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      signal.removeEventListener("abort", onAbort);
      listeners.delete(finish);
      if (!listeners.size) { waiters.delete(job); clearJobNotification(job); }
      state.__gildraAuctionJobWaiterCount = Math.max(0, (state.__gildraAuctionJobWaiterCount ?? 1) - 1);
      if (error !== undefined) { reject(error); return; }
      try { resolve(getAuctionGearJob(owner, id)); } catch (failure) { reject(failure); }
    };
    const onAbort = () => finish(signal.reason ?? new DOMException("Aborted", "AbortError"));
    listeners.add(finish); waiters.set(job, listeners);
    state.__gildraAuctionJobWaiterCount = (state.__gildraAuctionJobWaiterCount ?? 0) + 1;
    const timer = setTimeout(finish, jobWaitMs);
    signal.addEventListener("abort", onAbort, { once: true });
    // A publication/abort at the registration boundary must not be lost. The
    // revision is opaque, so clients cannot carry an old version across restart.
    if (signal.aborted) { onAbort(); return; }
    try {
      const latest = getAuctionGearJob(owner, id);
      if (!latest || !active(latest) || latest.revision !== after || jobs.get(id) !== job) finish();
    } catch (error) { finish(error); }
  });
}
export function validAuctionGearClientRequestId(value: unknown): value is string {
  return typeof value === "string" && /^[A-Za-z0-9_-]{16,100}$/.test(value);
}
/** Private fingerprint comparison also permits replay after context eviction. */
export function replayAuctionGearJob(owner: string, clientRequestId: string, requestFingerprint: string) {
  cleanup();
  const job = [...jobs.values()].find(job => job.owner === owner && job.clientRequestId === clientRequestId);
  if (!job || !hydrate(job)) return null;
  if (job.cancelledBeforeAcceptance) return view(job);
  if (job.requestFingerprint !== requestFingerprint) throw new Error("invalid_plan_request");
  return view(job);
}
export function getAuctionGearJobByRequest(owner: string, clientRequestId: string, scope: NonNullable<AuctionGearJob["scope"]>) {
  cleanup();
  const job = [...jobs.values()].find(job => job.owner === owner && job.clientRequestId === clientRequestId &&
    job.scope?.characterSlug === scope.characterSlug && job.scope.locale === scope.locale);
  return job && hydrate(job) ? view(job) : null;
}
export function getActiveAuctionGearJob(owner: string, searchId: string) {
  cleanup();
  const job = [...jobs.values()].find(job => job.owner === owner && job.searchId === searchId &&
    (job.status === "queued" || job.status === "running"));
  return job ? view(job) : null;
}
/** Discovery never queues or resumes work; the owner must explicitly open it. */
export function getOwnerActiveAuctionGearJob(owner: string): AuctionGearActiveRecovery {
  cleanup();
  const job = [...jobs.values()].find(job => job.owner === owner && (job.status === "queued" || job.status === "running"));
  if (!job || !hydrate(job)) return { activeJob: null, formIntent: null };
  return { activeJob: view(job), formIntent: job.work?.action === "search" ? auctionGearFormIntent(job.work.input, job.scope) : null };
}
/** Scoped discovery works without browser storage. Only full-job intent is
 * exposed; it never starts work or refreshes old prices. */
export function getLatestAuctionGearFullJob(owner: string, scope: NonNullable<AuctionGearJob["scope"]>) {
  cleanup();
  const candidates = [...jobs.values()].filter(job => job.owner === owner && job.runMode === "full" &&
    job.scope?.characterSlug === scope.characterSlug && job.scope.locale === scope.locale)
    .sort((a, b) => b.recency - a.recency);
  for (const job of candidates) if (hydrate(job)) return { job: view(job),
    formIntent: job.work?.action === "search" ? auctionGearFormIntent(job.work.input, job.scope) : null };
  return { job: null, formIntent: null };
}
export function cancelAuctionGearJob(owner: string, id: string) {
  cleanup();
  const j = jobs.get(id);
  if (!j || j.owner !== owner || !hydrate(j)) return null;
  if (j.status === "queued" || j.status === "running") {
    const queued = j.status === "queued";
    j.cancellationPending = true;
    j.controller.abort();
    j.status = "cancelled";
    j.error = "cancelled";
    delete j.task;
    if (queued) settle(j);
    const queuedIndex = queue.indexOf(id);
    if (queuedIndex !== -1) queue.splice(queuedIndex, 1);
    try { persist(j); }
    catch (error) { notifyJobWaiters(j, new Error("auction_storage_unavailable")); throw error; }
    publishedJobChange(j);
  }
  return view(j);
}

/** Cancel even when its launching POST has not reached the queue yet. */
export function cancelAuctionGearRequest(owner: string, clientRequestId: string, scope: NonNullable<AuctionGearJob["scope"]>) {
  cleanup();
  if (!validAuctionGearClientRequestId(clientRequestId) || !scope.characterSlug || !["en", "ru"].includes(scope.locale)) throw new Error("invalid_plan_request");
  const existing = [...jobs.values()].find(j => j.owner === owner && j.clientRequestId === clientRequestId);
  if (existing) {
    if (existing.scope?.characterSlug !== scope.characterSlug || existing.scope.locale !== scope.locale) throw new Error("invalid_plan_request");
    return cancelAuctionGearJob(owner, existing.id);
  }
  const replaced = availableReplacement();
  const history = starts.get(owner) ?? { searches: [], continuations: [] };
  // Admission is a short rate window, independent of the thirty-minute ACK
  // lifetime. Existing identities above bypass it, including accepted jobs.
  if ((history.cancellations?.length ?? 0) >= 60) throw new Error("plan_rate_limited");
  const j: Job = { id: randomUUID(), owner, clientRequestId, scope: { ...scope },
    status: "cancelled", progress: null, result: null, error: "cancelled", cancelledBeforeAcceptance: true,
    controller: new AbortController(), expires: Date.now() + 30 * 60_000, createdAt: Date.now(), continuation: false, recency: nextRecency() };
  retainJob(j, replaced);
  (history.cancellations ??= []).push(j.createdAt); starts.set(owner, history);
  return view(j);
}

/** Only an authenticated owner's route may attach a fresh token to parked work. */
export function getAuctionGearPendingWork(owner: string, id: string) {
  cleanup();
  const j = jobs.get(id);
  return j?.owner === owner && j.status === "queued" && !j.task && hydrate(j) ? j.work ?? null : null;
}

export function resumeAuctionGearJob(owner: string, id: string, task: AuctionGearTask,
  options: { onSettled?: () => void; clearResult?: boolean } = {}) {
  cleanup();
  const j = jobs.get(id);
  if (!j || j.owner !== owner || j.status !== "queued" || j.task || !hydrate(j) || !j.work) return false;
  if (queue.length >= 8) throw new Error("plan_queue_full");
  if (options.clearResult) {
    const previous = { result: j.result, progress: j.progress };
    j.result = null; j.progress = null;
    try { persist(j); } catch (error) { Object.assign(j, previous); throw error; }
    publishedJobChange(j);
    if (j.work.action === "assemble") recoveryContinuations.add(j);
  }
  j.task = task; j.onSettled = options.onSettled;
  diagnostics.set(j, { queued: performance.now(), metrics: createAuctionGearDiagnostics() });
  queue.push(j.id);
  void drain();
  return true;
}
