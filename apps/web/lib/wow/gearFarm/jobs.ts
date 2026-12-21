import "server-only";
import { queueSeconds } from "./wait";
import { farmArchive, archiveLifetime } from "./archive";
import { farmScopeKey, parseFarmJob } from "./recovery";
import { randomUUID } from "node:crypto";
import type { FarmProgress, GearFarmJob, GearFarmResult } from "./types";
import { farmJobActive, sameFarmScope, validateFarmRequestId, type GearFarmScope } from "./recovery";
export type { GearFarmJob } from "./types";
type Task = (signal: AbortSignal, progress: (p: FarmProgress) => void, reserveTank: () => Promise<void>) => Promise<GearFarmResult>;
type Identity = { scope: GearFarmScope; clientRequestId: string };
type Job = GearFarmJob & Partial<Identity> & {
  owner: string;
  controller: AbortController;
  task?: Task;
  createdAt: number;
  expiresAt: number;
  cancelledBeforeAcceptance?: boolean;
};
function snapshot(j: Job) {
  return { id: j.id, status: j.status, progress: j.progress, result: j.result, error: j.error,
    createdAt: j.createdAt, expiresAt: j.expiresAt,
    ...(j.scope ? { scope: { ...j.scope }, clientRequestId: j.clientRequestId! } : {}) };
}
/** Single-process queue. Browser lifetime and request transport never own task cancellation. */
export function createGearFarmJobStore(options: { now?: () => number; retentionMs?: number; deadlineMs?: number; concurrency?: number } = {}) {
  const now = options.now ?? Date.now, retention = options.retentionMs ?? 30 * 60_000, deadline = options.deadlineMs ?? 10 * 60_000;
  const jobs = new Map<string, Job>(), queue: string[] = [];
  const concurrency = options.concurrency ?? 1;
  if (![1,2].includes(concurrency)) throw new Error("invalid_concurrency");
  // A full tank search can consume both simulation slots for several minutes.
  // Keep the second job visible in the queue while it waits for the first.
  // The store admits at most two tasks, so at most one can be waiting here.
  let tankOwner: Job | undefined;
  let tankWait: {job:Job; resume:()=>void} | undefined;
  const samples: number[] = [];
  const active = new Map<Job, number>();
  const view = (job: Job): ReturnType<typeof snapshot> & Pick<GearFarmJob,"queuePosition"|"waitSeconds"> => {
    if (job.status !== "queued") return snapshot(job);
    const queuePosition = tankWait?.job===job ? 1 : queue.indexOf(job.id) + (tankWait ? 2 : 1);
    const ages = [...active].filter(([entry]) => entry.status === "running" &&
      (tankWait?.job !== job || entry === tankOwner)).map(([,start]) => now()-start);
    const waitSeconds = queueSeconds(samples, ages, queuePosition);
    return { ...snapshot(job), queuePosition, ...(waitSeconds ? {waitSeconds} : {}) };
  };
  let running = 0;
  const retainUntil = (job: Partial<Identity>) => Math.max(now(), Number(job.clientRequestId?.split(":", 1)[0]) || 0) + retention;
  const archive = (owner: string, scope: GearFarmScope) => farmArchive(JSON.stringify(["job",owner,farmScopeKey(scope)]));
  const last = (owner:string, scope:GearFarmScope) =>
    farmArchive(JSON.stringify(["last",owner,scope.characterSlug,scope.profileKey,scope.locale]));
  function saved(owner: string, scope?: GearFarmScope, id?: string, request?: string) {
    if (!scope) return null;
    try {
      const job = parseFarmJob(archive(owner,scope)?.read(),scope);
      return job.status === "completed" && job.expiresAt > now() && (!id || job.id === id) &&
        (!request || job.clientRequestId === request) ? job : null;
    } catch { return null; }
  }
  // Only persist the accepted request identity. Rebuild the task from a fresh
  // authenticated poll, never from a saved token or character snapshot.
  const pending = (owner:string) => farmArchive(JSON.stringify(["pending-v1",owner]));
  function interrupted(owner:string, scope:GearFarmScope, id?:string, request?:string) {
    try {
      const row=parseFarmJob(pending(owner)?.read(),scope);
      if(!farmJobActive(row) || row.expiresAt<=now() || (id && row.id!==id) ||
         (request && row.clientRequestId!==request) || saved(owner,scope,row.id)) return;
      validateFarmRequestId(row.clientRequestId,now());
      return row;
    } catch { return; }
  }
  function forget(job:Job) {
    if(!job.scope) return;
    const file=pending(job.owner);
    if(file?.read()?.id===job.id) file?.save(null);
  }
  function cleanup() {
    const cutoff = now();
    for (const [id, job] of jobs) if (job.expiresAt <= cutoff) {
      forget(job);
      job.controller.abort(new Error("plan_timed_out"));
      if (job.status === "running" || tankWait?.job === job) {
        job.status = "failed";
        job.error = "plan_timed_out";
        job.expiresAt = retainUntil(job);
      } else jobs.delete(id);
    }
    for (let i = queue.length - 1; i >= 0; i--) if (jobs.get(queue[i])?.status !== "queued") queue.splice(i, 1);
  }
  function owned(owner: string, id: string, scope?: GearFarmScope) {
    const job = jobs.get(id);
    return job?.owner === owner && (!scope || job.scope && sameFarmScope(job.scope, scope)) ? job : undefined;
  }
  function requestJob(owner: string, identity: Identity) {
    const existing = [...jobs.values()].find(job => job.owner === owner && job.clientRequestId === identity.clientRequestId);
    if (existing && (!existing.scope || !sameFarmScope(existing.scope, identity.scope))) throw new Error("plan_request_conflict");
    return existing;
  }
  function create(owner: string, identity?: Identity, prior?: ReturnType<typeof interrupted>): Job {
    // Never evict an unexpired cancellation identity: an in-flight POST could otherwise resurrect it.
    if (jobs.size >= 200) throw new Error("plan_queue_full");
    const job: Job = { id: prior?.id ?? randomUUID(), owner, ...identity, ...(identity ? { scope: { ...identity.scope } } : {}),
      controller: new AbortController(), createdAt: prior?.createdAt ?? now(), expiresAt: prior?.expiresAt ?? retainUntil(identity ?? {}),
      status: "queued", progress: null, result: null, error: null };
    jobs.set(job.id, job);
    return job;
  }
  async function drain() {
    if (running >= concurrency) return;
    running++;
    try {
      while (queue.length) {
        cleanup();
        const job = jobs.get(queue.shift()!);
        if (!job || job.status !== "queued") continue;
        job.status = "running";
        job.expiresAt = now() + deadline;
        active.set(job, now());
        let tick = now(), warned = false;
        const report = (state: string) => console.info(JSON.stringify({
          event: "gear_search", game: "retail", state, activeMs: now()-active.get(job)!,
          totalMs: now()-job.createdAt, depth: queue.length + Number(!!tankWait)
        }));
        const watchdog = setInterval(() => {
          if (!warned && job.status === "running" && now()-tick >= 120_000) {
            warned = true;
            report("stalled");
          }
        }, 30_000);
        watchdog.unref();
        const expire = () => job.controller.abort(new Error("plan_timed_out"));
        let timeout = setTimeout(expire, deadline);
        let abort: (() => void) | undefined;
        try {
          const signal = job.controller.signal;
          const interrupted = new Promise<never>((_, reject) => {
            abort = () => reject(signal.reason ?? new Error("cancelled"));
            signal.addEventListener("abort", abort, { once: true });
          });
          const reserveTank = async () => {
            signal.throwIfAborted();
            if (tankOwner === job) return;
            if (tankOwner) {
              const remaining = job.expiresAt - now();
              if (remaining <= 0) throw new Error("plan_timed_out");
              clearTimeout(timeout);
              const paused = now();
              job.status = "queued";
              job.expiresAt = now() + retention;
              timeout = setTimeout(expire, retention);
              await new Promise<void>(resume => { tankWait = {job, resume}; });
              signal.throwIfAborted();
              if (job.expiresAt <= now()) throw new Error("plan_timed_out");
              // Restore only the unused active time. Profile loading counts.
              clearTimeout(timeout);
              active.set(job, active.get(job)! + (now()-paused));
              tick = now();
              job.status = "running";
              job.expiresAt = now() + remaining;
              timeout = setTimeout(expire, remaining);
            }
            tankOwner = job;
          };
          const task = job.task!(signal, progress => {
            if (!signal.aborted && job.status === "running" && jobs.get(job.id) === job) {
              if (!job.progress || progress.completed !== job.progress.completed || progress.phase !== job.progress.phase) {
                tick = now();
                warned = false;
              }
              const preview=progress.preview??job.progress?.preview;
              job.progress=preview?{...progress,preview}:progress;
            }
          }, reserveTank);
          // A late/non-cooperative task cannot hold the queue forever or republish after cancellation.
          const result = await Promise.race([task, interrupted]);
          signal.throwIfAborted();
          if (jobs.get(job.id) !== job || job.status !== "running") continue;
          job.result = result;
          job.status = "completed";
          if (job.scope && job.clientRequestId) {
            const expiresAt = now()+archiveLifetime;
            if (archive(job.owner,job.scope)?.save({...view(job), expiresAt})) {
              last(job.owner,job.scope)?.save({scope:job.scope,expiresAt});
            }
          }
        } catch (error) {
          if (jobs.get(job.id) !== job || !farmJobActive(job)) continue;
          job.status = "failed";
          const message = error instanceof Error ? error.message : "";
          job.error = /^[a-z_]{3,80}$/.test(message) ? message : "farm_plan_unavailable";
        } finally {
          clearInterval(watchdog);
          if (job.status === "completed") {
            samples.push(now()-active.get(job)!);
            if (samples.length > 30) samples.shift();
          }
          report(job.status);
          active.delete(job);
          forget(job);
          clearTimeout(timeout);
          if (tankOwner === job) tankOwner = undefined;
          if (tankWait && (tankWait.job === job || !tankOwner)) {
            const waiting = tankWait;
            tankWait = undefined;
            // Transfer ownership before the drain loop can start a third job.
            if (waiting.job !== job) tankOwner = waiting.job;
            waiting.resume();
          }
          if (abort) job.controller.signal.removeEventListener("abort", abort);
          delete job.task;
          if (jobs.get(job.id) === job) job.expiresAt = retainUntil(job);
        }
      }
    } finally { running--; }
  }
  return {
    enqueue(owner: string, task: Task, identity?: Identity) {
      cleanup();
      if (identity) {
        const existing = requestJob(owner, identity);
        if (existing) return view(existing);
        const completed = saved(owner,identity.scope,undefined,identity.clientRequestId);
        if (completed) return completed;
        validateFarmRequestId(identity.clientRequestId, now());
      }
      if ([...jobs.values()].some(job => job.owner === owner && farmJobActive(job))) throw new Error("plan_already_running");
      if (queue.length + (tankWait ? 1 : 0) >= 8) throw new Error("plan_queue_full");
      if ([...jobs.values()].filter(job => job.owner === owner && !job.cancelledBeforeAcceptance && job.createdAt > now() - 60_000).length >= 3) throw new Error("plan_rate_limited");
      const prior=identity && interrupted(owner,identity.scope,undefined,identity.clientRequestId);
      const job = create(owner, identity, prior);
      if(identity) pending(owner)?.save(snapshot(job));
      job.task = task;
      // Reserve up to 45 seconds of priority for narrow quick runs. Stable
      // sorting preserves FIFO ties and leaves an active tank reservation alone.
      const rank = (entry: Job) => entry.createdAt + (entry.scope && entry.scope.mode !== "full" &&
        (entry.scope.selectedSlots?.length ?? 99) <= 2 ? 0 : 45_000);
      queue.push(job.id);
      queue.sort((a,b) => rank(jobs.get(a)!) - rank(jobs.get(b)!));
      void drain();
      return view(job);
    },
    recover(owner:string, scope:GearFarmScope, task:Task, id?:string, request?:string) {
      cleanup();
      if (id && owned(owner,id,scope)) return null;
      const prior=interrupted(owner,scope,id,request);
      if(!prior || jobs.has(prior.id)) return null;
      return this.enqueue(owner,task,{scope,clientRequestId:prior.clientRequestId});
    },
    latest(owner:string, scope:GearFarmScope): GearFarmScope | null {
      const row = last(owner,scope)?.read();
      return row?.expiresAt > now() && saved(owner,row.scope) ? row.scope : null;
    },
    get(owner: string, id: string, scope?: GearFarmScope) {
      cleanup();
      const job = owned(owner, id, scope);
      return job ? view(job) : saved(owner,scope,id);
    },
    discover(owner: string, scope: GearFarmScope, clientRequestId?: string) {
      cleanup();
      // Map iteration is oldest first. Retain the newest active match,
      // otherwise the newest completed/cancelled request for this scope.
      let job: Job | undefined;
      for (const entry of jobs.values()) {
        if (entry.owner !== owner || !entry.scope || (clientRequestId && entry.clientRequestId !== clientRequestId)) continue;
        if (!sameFarmScope(entry.scope, scope)) continue;
        if (!job || !farmJobActive(job) || farmJobActive(entry)) job = entry;
      }
      return job ? view(job) : saved(owner,scope,undefined,clientRequestId);
    },
    cancel(owner: string, id: string, scope?: GearFarmScope) {
      cleanup();
      let job = owned(owner, id, scope);
      if(!job && scope) {
        const prior=interrupted(owner,scope,id);
        if(prior) job=create(owner,{scope,clientRequestId:prior.clientRequestId},prior);
      }
      if (!job) return null;
      if (farmJobActive(job)) {
        forget(job);
        job.status = "cancelled";
        job.error = "cancelled";
        job.expiresAt = retainUntil(job);
        job.controller.abort(new Error("cancelled"));
        delete job.task;
        const index = queue.indexOf(job.id);
        if (index !== -1) queue.splice(index, 1);
      }
      return view(job);
    },
    cancelRequest(owner: string, identity: Identity) {
      cleanup();
      const existing = requestJob(owner, identity);
      if (existing) return this.cancel(owner, existing.id, identity.scope)!;
      const prior=interrupted(owner,identity.scope,undefined,identity.clientRequestId);
      if(prior) return this.cancel(owner,prior.id,identity.scope)!;
      validateFarmRequestId(identity.clientRequestId, now());
      if ([...jobs.values()].filter(job => job.owner === owner && job.cancelledBeforeAcceptance).length >= 20) throw new Error("plan_rate_limited");
      const job = create(owner, identity);
      job.cancelledBeforeAcceptance = true;
      return this.cancel(owner, job.id, identity.scope)!;
    },
  };
}
const state = globalThis as typeof globalThis & { __gildraFarmJobStoreV3?: ReturnType<typeof createGearFarmJobStore> };
const store = state.__gildraFarmJobStoreV3 ??= createGearFarmJobStore({concurrency:2});
export const enqueueGearFarmJob = store.enqueue.bind(store);
export const recoverGearFarmJob = store.recover.bind(store);
export const latestGearFarmScope = store.latest.bind(store);
export const getGearFarmJob = store.get.bind(store);
export const discoverGearFarmJob = store.discover.bind(store);
export const cancelGearFarmJob = store.cancel.bind(store);
export const cancelGearFarmRequest = store.cancelRequest.bind(store);
