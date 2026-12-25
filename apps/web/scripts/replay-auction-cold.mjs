import {
  projectionPlan,
  projectNecks,
  competitiveNecks,
  projectionErrors,
} from "./replay-auction-neck-response.mjs";
import { rankRegion, rowsFor, confirmRegion, decisions } from "./replay-auction-region-combat.mjs";
import { marketDpsShortlist } from "../lib/wow/auctionGearMarketFinal.ts";

import { scaledNeckVariant } from "../lib/wow/auctionNeckBudget.ts";
import assert from "node:assert/strict";
import { hash } from "node:crypto";
import { execFileSync } from "node:child_process";
import { readFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { archive, readMarket } from "./replay-auction-region.mjs";
import { auditNecks, counts, necklaces } from "./replay-auction-necklaces.mjs";
import { nativeGearSimulationMeasurement } from "../lib/wow/gearSimulation.ts";
const read = (name, dir = archive) => JSON.parse(readFileSync(join(dir, name + ".json")));
const save = (name, data) => writeFileSync(join(archive, name + ".json"), JSON.stringify(data), { mode: 0o600 });

function mid1(path) {
  const source = readFileSync(path, "utf8");
  const slots = {
    head: "HEAD",
    shoulders: "SHOULDER",
    back: "BACK",
    chest: "CHEST",
    wrists: "WRIST",
    hands: "HANDS",
    waist: "WAIST",
    legs: "LEGS",
    feet: "FEET",
    finger1: "FINGER_1",
    finger2: "FINGER_2",
    trinket1: "TRINKET_1",
    trinket2: "TRINKET_2",
    main_hand: "MAIN_HAND",
    off_hand: "OFF_HAND",
  };
  const gear = [];
  for (const [name, type] of Object.entries(slots)) {
    const line = source.split(/\r?\n/).find((s) => s.startsWith(name + "="));
    const attrs = Object.fromEntries(
      line
        .split(",")
        .slice(1)
        .map((a) => a.split("=")),
    );
    assert.ok(Object.keys(attrs).every((k) => ["id", "bonus_id", "gem_id", "enchant_id"].includes(k)));
    const item = {
      item: { id: Number(attrs.id) },
      slot: { type },
      bonus_list: attrs.bonus_id.split("/").map(Number),
    };
    if (attrs.gem_id) item.sockets = attrs.gem_id.split("/").map((id) => ({ item: { id: Number(id) } }));
    if (name === "head") {
      assert.equal(item.sockets[0].item.id, 240983);
      item.sockets[0].item.id = 240900;
    }
    if (attrs.enchant_id)
      item.enchantments = [
        { enchantment_id: Number(attrs.enchant_id), enchantment_slot: { id: 0, type: "PERMANENT" } },
      ];
    gear.push(item);
  }
  // Pinned 18428cd rejects the MID1 hash at node 109391. Keep its equipment,
  // but explicitly use the accepted Fury loadout from the same revision.
  const talentSource = readFileSync(join(path, "../../MID2/MID2_Warrior_Fury.simc"), "utf8");
  save("mid1", {
    source: hash("sha256", source),
    talentSource: hash("sha256", talentSource),
    talents: talentSource.match(/^talents=(\S+)/m)[1],
    gear,
  });
}
// Reproduce M28 admission, before the US snapshot exposed an additional track.
function frozenVariant(offer, native) {
  return !offer.bonusIds.some((b) => b === 12841 || b === 42) && scaledNeckVariant(offer, native);
}
export function coldModel(region, expanded = false, dir = archive) {
  const { input, variants, candidates, lots } = auditNecks(
    region,
    dir,
    true,
    expanded ? scaledNeckVariant : frozenVariant,
    dir,
  );
  const { gear, talents } = read("mid1", dir);
  const neck = input.equipment.equipped_items.find((x) => x.slot.type === "NECK");
  assert.equal(neck.item.id, 273781);
  assert.equal(gear.length, 15);
  assert.equal(new Set([...gear, neck].map((x) => x.slot.type)).size, 16);
  const equipment = { equipped_items: [...gear, neck] };
  const sha256 = hash("sha256", JSON.stringify([input.sha256, equipment, talents]));
  const keys = ["empty/0", "equipped/0", "equipped/240971", "equipped/240983"];
  for (const key of candidates.keys()) {
    const v = variants.get(key);
    keys.push(key + "/0");
    if (v.itemLevel >= 80 && v.enhancements.socketCount) {
      assert.deepEqual(v.enhancements.socketColors, [14, 0, 0]);
      keys.push(key + "/240971", key + "/240983");
    }
  }
  return {
    dir,
    input: { ...input, equipment, talents, sha256 },
    sha256,
    candidates,
    lots,
    variants,
    itemIds: necklaces(region, dir),
    keys: keys.sort(),
  };
}
export function stage(model, name, keys, run) {
  const start = performance.now();
  const unique = [...new Set(keys)].sort();
  assert.ok(unique.length && unique.every((k) => model.keys.includes(k)));
  if (run) {
    assert.equal(model.dir, archive);
    save(name + ".keys", unique);
    execFileSync(
      process.env.GILDRA_REPLAY_BIN,
      ["-test.run=^TestRegionColdStage$", "-test.parallel=5", "-test.timeout=45m"],
      { env: { ...process.env, GILDRA_COLD_STAGE: name, GILDRA_REGION_REPLAY: archive }, stdio: "inherit" },
    );
  }
  const data = read(name + ".scores", model.dir);
  assert.equal(data.sha256, model.sha256);
  assert.deepEqual(Object.keys(data.scores).sort(), unique);
  const expected = {
    probe: 100,
    retry: 100,
    screen: 100,
    short: 750,
    guard: 750,
    guardconfirm: 2000,
    oracle: 750,
    additional: 750,
    confirm: 2000,
    oracleconfirm: 2000,
  }[name];
  const scores = new Map(
    unique.map((k) => {
      const m = nativeGearSimulationMeasurement(data.scores[k]);
      assert.ok(
        m.iterations === expected && m.engine === "SimulationCraft 1210-01 · 18428cd" && !m.simcModelWarningV1,
      );
      return [k, m];
    }),
  );
  if (run) console.log({ name, n: unique.length, ms: performance.now() - start });
  return { scores, data };
}
export function paired(screen, verification) {
  return new Map([...screen].map(([key, v]) => [key, [v, verification?.get(key)]]));
}
function select(region, model, screen) {
  const summary = [];
  const keys = new Set();
  for (const market of region.realms.values()) {
    const rows = rowsFor(market, region.prices, { ...model, scores: paired(screen) });
    const ranks = ["empty", "equipped"].map((mode) => {
      const selected = marketDpsShortlist();
      for (const row of rows) {
        if (!row.auction && mode === "empty") continue;
        selected.offer(row.configuration, () => ({ ...row, simulation: row.scores[0] }), row.scores[0]);
      }
      const shortlist = selected.best.map((r) => r.configuration.key);
      assert.equal(shortlist.length, 5);
      for (const id of [mode + "/0", ...shortlist]) keys.add(id);
      return { mode, shortlist };
    });
    summary.push({ realm: market.connectedRealmId, ranks, receipts: rows.length });
  }
  return { summary, keys: [...keys].sort() };
}

// Candidate generation only sees measured probes and prices. The separate
// exhaustive run is opened exclusively by the audit, after finalists are fixed.
export function hybrid(region, model, run, guard = false) {
  const plan = projectionPlan(model);
  const probes = stage(
    model,
    "probe",
    model.keys.filter((k) => !plan.predicted.has(k)),
    run,
  ).scores;
  const { estimates, rustMs } = projectNecks(plan, (k) => probes.get(k).dps);
  const screen = new Map([...probes, ...estimates]);
  const { retry, active } = competitiveNecks(region, model, paired(screen), plan.predicted);
  assert.deepEqual([...active].sort(), model.keys);
  const retries = retry.size ? stage(model, "retry", [...retry], run).scores : new Map();
  const refined = new Map([...screen, ...retries]);
  const { summary, keys } = select(region, model, refined);
  const expanded = new Set(keys);
  if (guard) {
    for (const entry of summary) {
      const rows = rowsFor(region.realms.get(entry.realm), region.prices, { ...model, scores: paired(refined) });
      for (const row of entry.ranks) {
        const eligible = rows.filter((r) => r.auction || row.mode === "equipped");
        const band = contenderBand(eligible);
        row.candidates = [...new Set([...row.shortlist, ...band])];
        for (const key of row.candidates) expanded.add(key);
      }
    }
  }
  const short = stage(model, guard ? "guard" : "short", [...expanded], run).scores;
  if (guard) {
    for (const entry of summary) {
      const rows = rowsFor(region.realms.get(entry.realm), region.prices, { ...model, scores: paired(refined) });
      for (const row of entry.ranks) {
        const best = marketDpsShortlist();
        for (const r of rows) {
          const id = r.configuration.key;
          if (!row.candidates.includes(id)) continue;
          const simulation = short.get(id);
          best.offer(r.configuration, () => ({ ...r, simulation }), simulation);
        }
        row.shortlist = best.best.map((r) => r.configuration.key);
        assert.equal(row.shortlist.length, 5);
      }
    }
  }
  const finalKeys = summary.flatMap((s) => s.ranks.flatMap((r) => [r.mode + "/0", ...r.shortlist]));
  const confirm = stage(model, guard ? "guardconfirm" : "confirm", finalKeys, run).data;
  return { summary, keys, probes, estimates, screen, retries, refined, short, confirm, rustMs };
}
function full(region, model, run) {
  const oracle = stage(model, "oracle", model.keys, run).scores;
  const { summary, keys } = select(region, model, oracle);
  const confirm = stage(model, "oracleconfirm", keys, run).data;
  return { summary, keys, oracle, confirm };
}
// Offline sensitivity test: which configurations can still lead if short
// simulations and estimates err in opposite directions? Compute the candidate
// band without access to the oracle. The margin is heuristic, not a CI proof.
export function contenderBand(rows, visit) {
  // A single budget needs only the final frontier. The exhaustive audit
  // visits intermediate budgets without retaining their candidate lists.
  const byPrice = visit ? rows.slice().sort((a, b) => a.cost - b.cost) : rows;
  let lower = 0,
    compactAt = 64;
  const best = marketDpsShortlist();
  const upper = new Map();
  function compact() {
    for (const [key, limit] of upper) if (limit < lower) upper.delete(key);
    // Amortize scans even if the whole market is statistically tied.
    compactAt = Math.max(64, upper.size * 2);
  }
  let frontier = [];
  for (const [i, row] of byPrice.entries()) {
    const { dps, dpsError } = row.scores[0];
    best.offer(row.configuration, () => ({ ...row, simulation: row.scores[0] }), row.scores[0]);
    const margin = dpsError === undefined ? dps * 0.01 : 2 * dpsError;
    lower = Math.max(lower, dps - margin);
    // A discarded upper bound cannot beat a future, higher lower bound.
    if (dps + margin >= lower) upper.set(row.configuration.key, dps + margin);
    if (i + 1 < byPrice.length && (!visit || row.cost === byPrice[i + 1].cost)) {
      if (upper.size >= compactAt) compact();
      continue;
    }
    compact();
    frontier = [...new Set([...upper.keys(), ...best.best.map((r) => r.configuration.key)])];
    visit?.(frontier, row.cost);
  }
  return frontier;
}
export function auditBands(region, model, screen, oracle) {
  const all = new Set();
  const measured = { ...model, scores: paired(screen) };
  const results = [];
  for (const market of region.realms.values()) {
    const rows = rowsFor(market, region.prices, measured);
    for (const mode of ["empty", "equipped"]) {
      const available = rows.filter((r) => r.auction || mode === "equipped");
      // Ties in verified DPS go to the cheapest receipt, then its key.
      const sorted = available.sort(
        (a, b) => a.cost - b.cost || a.configuration.key.localeCompare(b.configuration.key),
      );
      let leader,
        exact = 0;
      let best = -Infinity,
        hits = 0,
        j = 0,
        cursor = 0,
        max = 0;
      const last = contenderBand(sorted, (keys, cost) => {
        while (cursor < sorted.length && sorted[cursor].cost <= cost) {
          const key = sorted[cursor++].configuration.key;
          const dps = oracle.get(key).dps;
          if (dps > best) {
            best = dps;
            leader = key;
          }
        }
        if (keys.includes(leader)) exact++;
        j++;
        max = Math.max(max, keys.length);
        for (const k of keys) all.add(k);
        if (keys.some((k) => oracle.get(k).dps === best)) hits++;
      });
      results.push({
        realm: market.connectedRealmId,
        mode,
        hits,
        exact,
        thresholds: j,
        last: last.length,
        max,
      });
    }
  }
  return { results, distinct: all.size };
}
export async function compareGuard(region, model) {
  const g = hybrid(region, model, false, true);
  const f = full(region, model, false);
  for (const [key, value] of g.short) assert.deepEqual(value, f.oracle.get(key));
  const scored = { ...model, scores: paired(new Map([...g.refined, ...g.short]), g.short) };
  const confirmed = confirmRegion(region, g.summary, g.confirm, scored);
  const reference = confirmRegion(region, f.summary, f.confirm, scored);
  const decision = await decisions(region, g.summary, g.confirm, scored);
  return {
    checked: g.short.size,
    confirmed: Object.keys(g.confirm.scores).length,
    candidateCounts: g.summary.flatMap((s) => s.ranks.map((r) => r.candidates.length)),
    matches: confirmed.map((r, i) => r.leader === reference[i].leader),
    gaps: confirmed.map((r, i) => reference[i].dps - r.dps),
    decision,
  };
}
export async function auditCold(region, model) {
  const h = hybrid(region, model, false);
  const f = full(region, model, false);
  for (const [key, value] of h.short) assert.deepEqual(value, f.oracle.get(key));
  const direct = stage(model, "screen", model.keys, false).scores;
  for (const [key, value] of [...h.probes, ...h.retries]) assert.deepEqual(value, direct.get(key));
  const native = rankRegion(region, { ...model, scores: paired(direct, f.oracle) });
  const directErrors = projectionErrors(
    direct,
    (id) => direct.get(id).dps,
    (id) => f.oracle.get(id).dps,
  );
  // Counterfactual cost of promoting the same preselected retries straight
  // to 750. The key set comes from the screening run, never the oracle.
  const promoted = new Map(h.screen);
  for (const key of h.retries.keys()) promoted.set(key, f.oracle.get(key));
  const stronger = rankRegion(region, { ...model, scores: paired(promoted, f.oracle) });
  const before = rankRegion(region, { ...model, scores: paired(h.screen, f.oracle) });
  const scored = { ...model, scores: paired(h.refined, f.oracle) };
  const summary = rankRegion(region, scored);
  const compact = (s) => s.flatMap((r) => r.ranks.map((x) => [r.realm, x.mode, x.shortlist]));
  assert.deepEqual(compact(summary), compact(h.summary));
  const verified = confirmRegion(region, summary, h.confirm, scored);
  const oracleSummary = rankRegion(region, { ...model, scores: paired(f.oracle, f.oracle) });
  assert.deepEqual(compact(oracleSummary), compact(f.summary));
  const all = confirmRegion(region, oracleSummary, f.confirm, scored);
  for (const [key, value] of Object.entries(f.confirm.scores))
    if (Object.hasOwn(h.confirm.scores, key)) assert.deepEqual(value, h.confirm.scores[key]);
  const decision = await decisions(region, summary, h.confirm, {
    ...model,
    scores: paired(new Map([...h.refined, ...h.short]), h.short),
  });
  const errors = projectionErrors(
    h.estimates,
    (id) => h.probes.get(id).dps,
    (id) => f.oracle.get(id).dps,
  );
  const mean = (key) => errors.reduce((s, e) => s + e[key], 0) / errors.length;
  const retained = errors.filter((e) => !h.retries.has(e.id));
  const match = verified.map((v, i) => v.leader === all[i].leader);
  const shortlistMatch = compact(summary).map(
    ([, , ids], i) => ids.includes(all[i].leader) || all[i].leader === all[i].mode + "/0",
  );
  return {
    band: auditBands(region, model, h.refined, f.oracle),
    lots: counts(model.lots),
    match,
    shortlistMatch,
    directMax: Math.max(...directErrors.map((e) => e.error)),
    directOver: directErrors.filter((e) => e.error > 0.5).length,
    retained: retained.length,
    retainedMax: Math.max(...retained.map((e) => e.error)),
    receipts: summary.map((s) => s.receipts),
    variants: model.variants.size,
    admitted: model.candidates.size,
    total: model.keys.length,
    probes: h.probes.size,
    estimated: errors.length,
    retry: h.retries.size,
    finalists: h.keys.length,
    fullFinalists: f.keys.length,
    oracleWinners: oracleSummary.flatMap((s) => s.ranks.map((r) => r.winner?.key ?? r.mode + "/0")),
    rustMs: h.rustMs,
    max: Math.max(...errors.map((e) => e.error)),
    over: errors.filter((e) => e.error > 0.5).length,
    mae: [mean("empty"), mean("equipped")],
    ranks: summary.flatMap((s, i) =>
      s.ranks.map((r, j) => ({
        realm: s.realm,
        mode: r.mode,
        thresholds: r.thresholds,
        promoted: stronger[i].ranks[j].hits,
        native: native[i].ranks[j].hits,
        before: before[i].ranks[j].hits,
        hits: r.hits,
        first: r.first,
        keep: r.keep,
        loss: r.worstLoss,
      })),
    ),
    verified,
    all,
    decision,
  };
}
export function expandedCoverage(region, model, run = false) {
  const expanded = coldModel(region, true);
  assert.equal(expanded.sha256, model.sha256);
  const extra = expanded.keys.filter((k) => !model.keys.includes(k));
  const known = stage(model, "oracle", model.keys, false).scores;
  const more = stage(expanded, "additional", extra, run).scores;
  const all = new Map([...known, ...more]);
  assert.equal(all.size, expanded.keys.length);
  const summary = rankRegion(region, { ...expanded, scores: paired(all, all) });
  return {
    extra: extra.length,
    lots: counts(expanded.lots),
    winners: summary.flatMap((s) => s.ranks.map((r) => r.winner?.key ?? r.mode + "/0")),
    addedBest: Math.max(...[...more.values()].map((m) => m.dps)),
  };
}
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const [mode = "audit", path] = process.argv.slice(2);
  const start = performance.now();
  if (mode === "profile") mid1(path);
  const region = readMarket(),
    model = coldModel(region);
  if (mode === "profile") {
    save("cold.input", model.input);
    console.log(model.keys.length, counts(model.lots));
  } else if (mode === "compare") console.log(JSON.stringify(await compareGuard(region, model)));
  else if (mode === "audit") console.log(JSON.stringify(await auditCold(region, model)));
  else {
    assert.ok(process.env.GILDRA_REPLAY_BIN && process.env.GILDRA_ROTATION_SIMC);
    save("cold.input", model.input);
    if (mode === "additional") console.log(expandedCoverage(region, model, true));
    else if (mode === "guard") hybrid(region, model, true, true);
    else if (mode === "hybrid") hybrid(region, model, true);
    else if (mode === "full") full(region, model, true);
    else if (mode === "oracle" || mode === "screen") stage(model, mode, model.keys, true);
    else if (mode === "finish") {
      const { scores } = stage(model, "oracle", model.keys, false);
      stage(model, "oracleconfirm", select(region, model, scores).keys, true);
    } else throw Error("unknown mode");
    console.log({ mode, ms: performance.now() - start, nodePeakKiB: process.resourceUsage().maxRSS });
  }
}
