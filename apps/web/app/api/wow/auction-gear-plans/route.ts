import { missingGenerator } from "@/lib/wow/gear/combatPolicy";
import { createHash } from "node:crypto";
import { NextResponse } from "next/server";
import { auth } from "@/auth";
import { goldToCopper } from "@/lib/wow/auctionMarket";
import { startAuctionGearSearch, continueAuctionGearSearch, assembleAuctionGearSearch, selectedAuctionGearAssemblyOptions, verifyAuctionGearSearch } from "@/lib/wow/auctionGearRunner";
import { enqueueAuctionGearJob, getAuctionGearJob, waitForAuctionGearJob, validAuctionGearJobRevision, getAuctionGearJobByRequest, validAuctionGearClientRequestId, replayAuctionGearJob, cancelAuctionGearJob, cancelAuctionGearRequest, getOwnerActiveAuctionGearJob, getLatestAuctionGearFullJob, auctionGearFormIntent, type AuctionGearTask } from "@/lib/wow/auctionGearJobs";
import { fullAuctionGearTask } from "@/lib/wow/auctionGearBackground";
import { getAuctionGearSearch, reserveAuctionGearSearch, saveAuctionGearSearch, type AuctionGearSearchEntry } from "@/lib/wow/auctionGearSearchStore";
import { resumeOwnedAuctionGearWork } from "@/lib/wow/auctionGearWork";
import { recoverAuctionGearSearch } from "@/lib/wow/auctionGearRecovery";
import { auctionGearSlots, parseAuctionGearSlots } from "@/lib/wow/auctionGearSelection";
import { auctionGearSelectionBodyLimit, decodeAuctionGearSelectionTransport } from "@/lib/wow/auctionGearSelectionTransport";
import { parseAuctionGearEncounter, parseAuctionGearCompareScenarios } from "@/lib/wow/auctionGearScenarios";
import { parseAuctionGearEnhancementMode } from "@/lib/wow/auctionGearEnhancementMode";
import type { GearSimulationScenario } from "@/lib/wow/gearSimulation";
export const dynamic = "force-dynamic";
// A rename can succeed before its directory fsync fails. If memory is rolled
// back, the next admission must repair disk even when its selection is equal.
const selectionDurabilityUnknown = new WeakSet<AuctionGearSearchEntry>();
function reply(body: unknown, status = 200) {
  return NextResponse.json(body, {
    status,
    headers: {
      "Cache-Control": "private, no-store",
      "X-Content-Type-Options": "nosniff"
    }
  });
}
function sameOrigin(r: Request) {
  if (r.headers.get("sec-fetch-site") === "cross-site") return false;
  const origin = r.headers.get("origin");
  if (!origin) return true;
  try {
    return new URL(origin).host === (r.headers.get("x-forwarded-host") ?? r.headers.get("host"));
  } catch {
    return false;
  }
}
async function owner() {
  const session = await auth();
  const token = session?.battleNetAccessToken;
  return token ? {
    id: createHash("sha256").update(`battle-net:${token}`).digest("hex"),
    token
  } : null;
}
function activePlan(ownerId: string) {
  const recovery = getOwnerActiveAuctionGearJob(ownerId);
  const job = recovery.activeJob;
  if (job?.searchId && !recovery.formIntent) {
    const entry = getAuctionGearSearch(ownerId, job.searchId);
    recovery.formIntent = auctionGearFormIntent(entry?.context.input, job.scope);
  }
  return recovery;
}
function queueFailure(ownerId: string, code: string) {
  return reply({ error: code, ...(code === "plan_already_running" ? activePlan(ownerId) : {}) },
    code === "invalid_auction_selection" || code === "invalid_plan_request" ? 400 : code === "plan_already_running" ? 409 : code === "plan_rate_limited" ? 429 : 503);
}
async function readPlan(request: Request) {
  if (!sameOrigin(request)) return reply({
    error: "cross_site_blocked"
  }, 403);
  const user = await owner();
  if (!user) return reply({
    error: "session_expired"
  }, 401);
  const params = new URL(request.url).searchParams;
  if (params.has("latest")) {
    const characterSlug = params.get("characterSlug") ?? "", locale = params.get("locale");
    if (params.get("latest") !== "1" || params.size !== 3 || !characterSlug || characterSlug.length > 180 ||
        (locale !== "en" && locale !== "ru")) return reply({ error: "invalid_plan_request" }, 400);
    const recovered = getLatestAuctionGearFullJob(user.id, { characterSlug, locale });
    const entry = recovered.job?.searchId ? getAuctionGearSearch(user.id, recovered.job.searchId) : null;
    if (recovered.job && !recovered.formIntent) recovered.formIntent = auctionGearFormIntent(entry?.context.input, recovered.job.scope);
    return reply({ ...recovered, specializationSlug: entry?.context.specSlug ?? null,
      excludedOptionIds: [...(entry?.excludedOptionIds ?? [])], excludedVariantKeys: [...(entry?.excludedVariantKeys ?? [])] });
  }
  const after = params.get("after");
  if (params.has("after") && (params.getAll("after").length !== 1 || !validAuctionGearJobRevision(after) ||
      params.getAll("id").length !== 1 || !params.get("id") || params.has("active") ||
      params.has("clientRequestId") || params.has("searchId"))) {
    return reply({ error: "invalid_plan_request" }, 400);
  }
  if (params.has("active")) {
    if (params.get("active") !== "1" || params.size !== 1) return reply({ error: "invalid_plan_request" }, 400);
    return reply(activePlan(user.id));
  }
  if (params.has("clientRequestId")) {
    const clientRequestId = params.get("clientRequestId"), characterSlug = params.get("characterSlug") ?? "", locale = params.get("locale");
    if (params.has("id") || params.has("searchId") || !validAuctionGearClientRequestId(clientRequestId) ||
        !characterSlug || characterSlug.length > 180 || (locale !== "en" && locale !== "ru")) return reply({ error: "invalid_plan_request" }, 400);
    const job = getAuctionGearJobByRequest(user.id, clientRequestId, { characterSlug, locale });
    if (job) resumeOwnedAuctionGearWork(user.id, job.id, user.token);
    return job ? reply(getAuctionGearJob(user.id, job.id)) : reply({ error: "plan_not_found" }, 404);
  }
  if (params.has("searchId")) {
    const searchId = params.get("searchId") ?? "", characterSlug = params.get("characterSlug") ?? "", locale = params.get("locale");
    if (params.has("id") || !searchId || searchId.length > 100 || !characterSlug || characterSlug.length > 180 ||
        (locale !== "en" && locale !== "ru")) return reply({ error: "invalid_plan_request" }, 400);
    const recovered = recoverAuctionGearSearch(user.id, searchId, characterSlug, locale);
    if (recovered?.activeJob) {
      resumeOwnedAuctionGearWork(user.id, recovered.activeJob.id, user.token);
      return reply(recoverAuctionGearSearch(user.id, searchId, characterSlug, locale));
    }
    return recovered ? reply(recovered) : reply({ error: "search_not_found" }, 404);
  }
  const job = getAuctionGearJob(user.id, params.get("id") ?? "");
  if (job && (params.has("characterSlug") || params.has("locale")) &&
      (!job.scope || params.get("characterSlug") !== job.scope.characterSlug || params.get("locale") !== job.scope.locale)) {
    return reply({ error: "plan_not_found" }, 404);
  }
  request.signal.throwIfAborted();
  if (job) resumeOwnedAuctionGearWork(user.id, job.id, user.token);
  if (job && after !== null) {
    try {
      // Ownership and character scope are checked before holding a request.
      // Waiting only observes this job; disconnecting does not cancel its work.
      const updated = await waitForAuctionGearJob(user.id, job.id, after, request.signal);
      if (!updated) return reply({ error: "plan_not_found" }, 404);
      if (params.get("haveResult") === "1" && updated.revision === after && updated.result &&
          (updated.status === "running" || updated.status === "queued")) {
        return reply({ ...updated, result: undefined, resultUnchanged: true });
      }
      return reply(updated);
    } catch (error) {
      if (error instanceof Error && error.message === "plan_wait_limit") return reply({ error: "plan_wait_limit" }, 429);
      throw error;
    }
  }
  return job ? reply(getAuctionGearJob(user.id, job.id)) : reply({
    error: "plan_not_found"
  }, 404);
}
async function deletePlan(request: Request) {
  if (!sameOrigin(request)) return reply({
    error: "cross_site_blocked"
  }, 403);
  const user = await owner();
  if (!user) return reply({
    error: "session_expired"
  }, 401);
  const params = new URL(request.url).searchParams;
  if (params.has("clientRequestId")) {
    const nonce = params.get("clientRequestId"), characterSlug = params.get("characterSlug") ?? "", locale = params.get("locale");
    if (params.has("id") || !validAuctionGearClientRequestId(nonce) || !characterSlug || characterSlug.length > 180 ||
        (locale !== "en" && locale !== "ru")) return reply({ error: "invalid_plan_request" }, 400);
    try { return reply(cancelAuctionGearRequest(user.id, nonce, { characterSlug, locale })); }
    catch (error) {
      const code = error instanceof Error ? error.message : "auction_storage_unavailable";
      return reply({ error: code }, code === "invalid_plan_request" ? 400 : code === "plan_rate_limited" ? 429 : 503);
    }
  }
  const job = cancelAuctionGearJob(user.id, params.get("id") ?? "");
  return job ? reply(job) : reply({
    error: "plan_not_found"
  }, 404);
}
async function postPlan(request: Request) {
  const acceptBefore = Date.now() + 30_000;
  if (!sameOrigin(request)) return reply({
    error: "cross_site_blocked"
  }, 403);
  const user = await owner();
  if (!user) return reply({
    error: "session_expired"
  }, 401);
  const reader = request.body?.getReader(), chunks: Uint8Array[] = [];
  let bytes = 0;
  if (reader) for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    bytes += value.byteLength;
    if (bytes > auctionGearSelectionBodyLimit) {
      await reader.cancel();
      return reply({ error: "request_too_large" }, 413);
    }
    chunks.push(value);
  }
  let body: Record<string, unknown>;
  try {
    body = JSON.parse(Buffer.concat(chunks).toString("utf8"));
    if (!body || typeof body !== "object" || Array.isArray(body)) throw new Error();
  } catch {
    return reply({
      error: "invalid_plan_request"
    }, 400);
  }
  if ("precalibrate" in body || "cancelCalibration" in body) {
    try {
      const { prepareAuctionWeights } = await import("@/lib/wow/auctionGearWarmup");
      const ready = await prepareAuctionWeights(user, body, request.signal, () => !!getOwnerActiveAuctionGearJob(user.id).activeJob);
      return reply({ ready });
    } catch { return reply({ error: "invalid_plan_request" }, 400); }
  }
  const action = body.action ?? "search";
  if (action !== "search" && action !== "resume" && action !== "assemble") return reply({ error: "invalid_plan_request" }, 400);
  if (body.runMode !== undefined && body.runMode !== "full") return reply({ error: "invalid_plan_request" }, 400);
  const execution = body.runMode === "full" ? { runMode: "full" as const } : {};
  let enhancementMode;
  try { enhancementMode = parseAuctionGearEnhancementMode(body.enhancementMode); }
  catch { return reply({ error: "invalid_plan_request" }, 400); }
  if (action === "assemble") {
    try { body = decodeAuctionGearSelectionTransport(body); }
    catch { return reply({ error: "invalid_auction_selection" }, 400); }
  }
  let clientRequestId: string | undefined;
  if (Object.hasOwn(body, "clientRequestId")) {
    if (!validAuctionGearClientRequestId(body.clientRequestId)) return reply({ error: "invalid_plan_request" }, 400);
    clientRequestId = body.clientRequestId;
  }
  if (action !== "search") {
    const keys = action === "resume" ? ["action", "searchId", "clientRequestId", "enhancementMode", "runMode"] : ["action", "searchId", "allowedOptionIds", "excludedOptionIds", "excludedVariantKeys", "clientRequestId", "enhancementMode", "runMode"];
    if (Object.keys(body).some(key => !keys.includes(key)) || typeof body.searchId !== "string" || body.searchId.length > 100) return reply({ error: "invalid_plan_request" }, 400);
    const hasAllowed = Object.hasOwn(body, "allowedOptionIds"), hasExcluded = Object.hasOwn(body, "excludedOptionIds");
    const hasVariants = Object.hasOwn(body, "excludedVariantKeys"), variants = body.excludedVariantKeys;
    if (hasVariants && (!hasExcluded || !Array.isArray(variants) || variants.length > 20000 || variants.some(key => typeof key !== "string" || !key || key.length > 240) || new Set(variants).size !== variants.length)) return reply({ error: "invalid_auction_selection" }, 400);
    if (hasAllowed && hasExcluded) return reply({ error: "invalid_auction_selection" }, 400);
    const ids = hasAllowed ? body.allowedOptionIds : hasExcluded ? body.excludedOptionIds : undefined;
    if (ids !== undefined && (!Array.isArray(ids) || (hasAllowed && !ids.length) ||
        ids.some(id => typeof id !== "string" || !id || id.length > 180) || new Set(ids).size !== ids.length)) return reply({ error: "invalid_auction_selection" }, 400);
    const requestFingerprint = clientRequestId ? createHash("sha256").update(JSON.stringify({ action, searchId: body.searchId,
      ...execution,
      ...(body.enhancementMode !== undefined ? { enhancementMode } : {}),
      ...(action === "assemble" ? { selection: { [hasAllowed ? "allowedOptionIds" : "excludedOptionIds"]: [...((ids as string[] | undefined) ?? [])].sort(), ...(hasVariants ? { excludedVariantKeys: [...variants as string[]].sort() } : {}) } } : {}),
    })).digest("hex") : undefined;
    if (clientRequestId) {
      try {
        const existing = replayAuctionGearJob(user.id, clientRequestId, requestFingerprint!);
        if (existing) {
          resumeOwnedAuctionGearWork(user.id, existing.id, user.token);
          return reply(getAuctionGearJob(user.id, existing.id), 202);
        }
      } catch (error) {
        if (error instanceof Error && error.message === "auction_storage_unavailable") throw error;
        return reply({ error: "invalid_plan_request" }, 400);
      }
    }
    // Only IDs cross the boundary. Prices, item effects and budget stay server-owned.
    const selection = hasAllowed ? body.allowedOptionIds : hasExcluded ? { excludedOptionIds: body.excludedOptionIds, ...(hasVariants ? { excludedVariantKeys: variants } : {}) } : undefined;
    const entry = getAuctionGearSearch(user.id, body.searchId);
    if (!entry) return reply({ error: "search_not_found" }, 404);
    // The goal belongs to the saved search. A different goal starts a new
    // search, keeping selection admission, checkpoints and recovery immutable.
    if (body.enhancementMode !== undefined && enhancementMode !== parseAuctionGearEnhancementMode(entry.context.input.enhancementMode)) {
      return reply({ error: "invalid_plan_request" }, 400);
    }
    let release: (() => void) | undefined;
    try {
      const allowed = action === "assemble" ? selectedAuctionGearAssemblyOptions(entry, selection) : null;
      release = reserveAuctionGearSearch(entry);
      request.signal.throwIfAborted();
      if (Date.now() > acceptBefore) throw new Error("plan_request_expired");
      const beforeAcceptance = allowed ? () => {
        const previous = entry.excludedOptionIds, previousVariants = entry.excludedVariantKeys;
        const ids = new Set(allowed.map(option => option.id));
        const next = hasExcluded ? [...body.excludedOptionIds as string[]]
          : entry.context.options.filter(option => !ids.has(option.id)).map(option => option.id);
        const nextVariants = hasVariants ? [...variants as string[]] : [];
        if (!selectionDurabilityUnknown.has(entry) && previous?.length === next.length && previous.every((id, index) => id === next[index]) &&
            previousVariants?.length === nextVariants.length && previousVariants.every((key, index) => key === nextVariants[index])) return;
        entry.excludedOptionIds = next;
        entry.excludedVariantKeys = nextVariants;
        try { saveAuctionGearSearch(entry); selectionDurabilityUnknown.delete(entry); }
        catch (error) {
          selectionDurabilityUnknown.add(entry);
          entry.excludedOptionIds = previous; entry.excludedVariantKeys = previousVariants; throw error;
        }
      } : undefined;
      const task: AuctionGearTask = async (signal, progress, hooks) => {
        entry.busy = true;
        try {
          await verifyAuctionGearSearch(entry, user.token, signal);
          return action === "resume" ? await continueAuctionGearSearch(entry, signal, progress, user.token, hooks.publishResult, execution.runMode === "full")
            : await assembleAuctionGearSearch(entry, selection, signal, progress, user.token, hooks.publishResult, execution.runMode === "full", true);
        } finally { entry.busy = false; }
      };
      const job = enqueueAuctionGearJob(user.id, execution.runMode ? fullAuctionGearTask(task, user.id, user.token, action === "assemble" ? selection as Parameters<typeof fullAuctionGearTask>[3] : undefined, true) : task,
        { continuation: true, searchId: entry.id, scope: { characterSlug: entry.context.input.characterSlug, locale: entry.context.input.locale },
        onSettled: release, beforeAcceptance, work: action === "assemble" ? { ...execution, action, searchId: entry.id, selection: selection as { excludedOptionIds: string[]; excludedVariantKeys?: string[] } | string[] | undefined }
          : { ...execution, action, searchId: entry.id }, ...(clientRequestId ? { clientRequestId, requestFingerprint } : {}) });
      return reply(job, 202);
    } catch (error) {
      release?.();
      const code = error instanceof Error ? error.message : "plan_queue_full";
      return queueFailure(user.id, code);
    }
  }
  if (Object.keys(body).some(key => !["action", "characterSlug", "budgetGold", "selectedSlots", "scenario", "combatPolicy", "fightLengthSeconds", "targets", "compareScenarios", "objective", "locale", "clientRequestId", "enhancementMode", "runMode"].includes(key))) return reply({ error: "invalid_plan_request" }, 400);
  const {
    characterSlug,
    scenario = "single-target",
    objective = "dps",
    locale = "ru"
  } = body;
  if (typeof characterSlug !== "string" || !characterSlug || characterSlug.length > 180 || typeof scenario !== "string" || !["single-target", "aoe", "execute"].includes(scenario) || typeof locale !== "string" || !["ru", "en"].includes(locale)) return reply({
    error: "invalid_plan_request"
  }, 400);
  if (objective !== "value" && objective !== "dps") return reply({ error: "invalid_auction_objective" }, 400);
  let encounter, compareScenarios;
  try { encounter = parseAuctionGearEncounter(body); compareScenarios = parseAuctionGearCompareScenarios(body.compareScenarios); }
  catch { return reply({ error: "invalid_plan_request" }, 400); }
  if (missingGenerator(encounter.combatPolicy)) return reply({ error: "invalid_plan_request" }, 400);
  let budgetCopper: number;
  try {
    budgetCopper = goldToCopper(body.budgetGold);
  } catch {
    return reply({
      error: "invalid_budget"
    }, 400);
  }
  let selectedSlots;
  try { selectedSlots = parseAuctionGearSlots(body.selectedSlots ?? [...auctionGearSlots]); }
  catch { return reply({ error: "invalid_equipment_slots" }, 400); }
  const requestFingerprint = clientRequestId ? createHash("sha256").update(JSON.stringify({
    ...execution,
    ...(body.enhancementMode !== undefined ? { enhancementMode } : {}),
    characterSlug, locale, budgetCopper, selectedSlots, scenario, ...(encounter.combatPolicy ? {combatPolicy:encounter.combatPolicy} : {}), ...(body.fightLengthSeconds !== undefined ? { fightLengthSeconds: encounter.fightLengthSeconds } : {}), ...(body.targets !== undefined ? { targets: encounter.targets } : {}), ...(body.compareScenarios !== undefined ? { compareScenarios } : {}), ...(objective === "value" ? { objective } : {}),
  })).digest("hex") : undefined;
  try {
    const input = {
      ...(body.enhancementMode !== undefined ? { enhancementMode } : {}),
      characterSlug,
      budgetCopper,
      selectedSlots,
      scenario: scenario as GearSimulationScenario,
      ...(encounter.combatPolicy ? {combatPolicy:encounter.combatPolicy} : {}), ...(body.fightLengthSeconds !== undefined ? { fightLengthSeconds: encounter.fightLengthSeconds } : {}),
      ...(body.targets !== undefined ? { targets: encounter.targets } : {}),
      ...(body.compareScenarios !== undefined ? { compareScenarios } : {}),
      objective: objective as "value" | "dps",
      locale: locale as "ru" | "en"
    };
    request.signal.throwIfAborted();
    if (Date.now() > acceptBefore) throw new Error("plan_request_expired");
    const task: AuctionGearTask = (signal, progress, hooks) => startAuctionGearSearch(input,
      user.id, user.token, signal, progress, hooks.searchCreated, hooks.publishResult, execution.runMode === "full");
    const job = enqueueAuctionGearJob(user.id, execution.runMode ? fullAuctionGearTask(task, user.id, user.token, undefined, true) : task, { scope: { characterSlug, locale: locale as "ru" | "en" },
      work: { ...execution, action: "search", input }, ...(clientRequestId ? { clientRequestId, requestFingerprint } : {}) });
    resumeOwnedAuctionGearWork(user.id, job.id, user.token);
    return reply(job, 202);
  } catch (error) {
    const code = error instanceof Error ? error.message : "plan_queue_full";
    return queueFailure(user.id, code);
  }
}

function guarded(handler: (request: Request) => Promise<Response>) {
  return async (request: Request) => {
    try { return await handler(request); }
    catch (error) {
      const message = error instanceof Error ? error.message : "";
      const code = /^[a-z_]{3,80}$/.test(message) ? message : "auction_plan_unavailable";
      return reply({ error: code }, 503);
    }
  };
}
export const GET = guarded(readPlan);
export const DELETE = guarded(deletePlan);
export const POST = guarded(postPlan);
