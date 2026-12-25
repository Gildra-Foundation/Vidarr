import assert from "node:assert/strict";
import { hash } from "node:crypto";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { pathToFileURL } from "node:url";
import { gzipSync, gunzipSync } from "node:zlib";
import { archive, readMarket } from "./replay-auction-region.mjs";
import { counts } from "./replay-auction-necklaces.mjs";
import { trinketPlan } from "./replay-auction-trinkets.mjs";
import { rankRings } from "./replay-auction-ring-combat.mjs";
import { distinctBand, shortlist, trinketScores, trinketTrial } from "./replay-auction-trinket-combat.mjs";
import { distinctFinalists, compareTrinketDecisions } from "./replay-auction-trinket-finalists.mjs";

const specs = [72, 251];
const stages = [
  "effects",
  "screen",
  "retained-screen",
  "guard",
  "fill",
  "selected-keys",
  "selected",
  "full",
  "retained-full",
  "oracle-keys",
  "oracle",
  "trace",
];
const files = specs.flatMap((spec) => [
  ...["trinket", "trinketrefs"].map((name) => (spec === 72 ? "" : "frost-") + name + ".scores.json"),
  ...stages.map((stage) => "trinkets-" + spec + "." + stage + ".json"),
]);
const name = "trinket-modern-base.json.gz";
const patch = hash("sha256", readFileSync(new URL("../../../infra/simc/modern-base.patch", import.meta.url)));
const read = (dir, file) => JSON.parse(readFileSync(join(dir, file)));
const templates = new Map([
  [245855, [220, 90, "stragiint", 62]],
  [265027, [100, 78, "agility", 20]],
  [274893, [100, 80, "stragiint", 20]],
]);

function checkMetadata(root, dir, spec) {
  const prefix = spec === 72 ? "" : "frost-";
  const controls = read(join(root, "trinkets"), "trinket.references.json");
  const changed = [];
  for (const kind of ["trinket", "trinketrefs"]) {
    const file = prefix + kind + ".scores.json";
    const before = read(join(root, "trinkets"), file);
    const after = read(dir, file);
    assert.equal(after.sha256, before.sha256);
    assert.equal(after.variants.length, before.variants.length);
    for (const [i, row] of after.variants.entries()) {
      const old = before.variants[i];
      const host = templates.get(row.itemId);
      // Only the plain deck is listed without bonuses. The other two corrected
      // records serve as reference controls for scaled, independently probed offers.
      if (!host || (kind === "trinket" && (row.itemId !== 245855 || old.itemLevel === 220))) {
        assert.deepEqual(row, old);
        continue;
      }
      const [level, required, field, value] = host;
      assert.equal(row.itemId, old.itemId);
      assert.equal(row.key, old.key);
      assert.equal(row.requiredLevel, required);
      assert.equal(row.itemLevel, level);
      assert.deepEqual(row.stats, { [field]: value });
      assert.notEqual(old.itemLevel, level);
      assert.deepEqual(
        { ...row, itemLevel: old.itemLevel, stats: old.stats, appliedStatsV1: old.appliedStatsV1 },
        old,
      );
      if (kind === "trinketrefs") {
        const ref = controls.find((r) => r.offer.itemId === row.itemId);
        assert.equal(ref.itemLevel, row.itemLevel);
        assert.equal(ref.requiredLevel, row.requiredLevel);
        assert.ok(!ref.offer.bonusIds.length && !ref.offer.modifiers.length && !ref.offer.contextId);
        changed.push(row.itemId);
      }
    }
  }
  return changed.sort((a, b) => a - b);
}

// Keep only the five distinct short keys at each price break. Compare the
// complete prefix after every offer at that price has entered the shortlist.
function distinctHits(plan, screen, full) {
  const { scenarios } = shortlist(plan, screen);
  const frozen = new Map();
  const price = (realm, control, cost) => JSON.stringify([realm, control, cost]);
  distinctFinalists(plan, scenarios, screen, false, 100, (realm, control, cost, keys) => {
    const id = price(realm, control, cost);
    assert.ok(!frozen.has(id));
    frozen.set(id, keys);
  });
  let hits = 0,
    thresholds = 0;
  distinctFinalists(plan, scenarios, full, false, 750, (realm, control, cost, [winner]) => {
    const id = price(realm, control, cost);
    if (frozen.get(id).includes(winner)) hits++;
    thresholds++;
    frozen.delete(id);
  });
  assert.equal(frozen.size, 0);
  return { hits, thresholds };
}

// Count real auctions, not profile runs or pairs. Preserve the full expected
// and registered effect lists so partial matches remain visible.
function driverGaps(market, plan, effects) {
  const byKey = new Map(effects.rows.map((row) => [row.key, row]));
  const groups = new Map();
  for (const { realm, gold } of plan.markets) {
    const pending = new Map(
      plan.lots.filter((l) => l.realm === realm && l.reason === "driver_unverified").map((l) => [l.auction, l]),
    );
    for (const offer of market.realms.get(realm).offers) {
      const lot = pending.get(offer.auctionId);
      if (!lot) continue;
      pending.delete(offer.auctionId);
      const { itemId, expected, found, baseDriversOnly } = byKey.get(lot.key);
      assert.equal(itemId, offer.itemId);
      const key = JSON.stringify([itemId, expected, found, baseDriversOnly]);
      const group = groups.get(key) ?? { itemId, expected, found, baseDriversOnly, lots: 0, inBudget: 0 };
      group.lots++;
      if (offer.buyoutCopper <= gold * 10000) group.inBudget++;
      groups.set(key, group);
    }
    assert.equal(pending.size, 0);
  }
  return [...groups.values()].sort((a, b) => b.inBudget - a.inBudget || b.lots - a.lots || a.itemId - b.itemId);
}

function verifyTarot(dir, plan, screen, trace) {
  const proofs = read(dir, "trinkets-" + plan.input.spec + ".effects.json").rows.filter((r) => r.tarotControl);
  assert.ok(proofs.length && proofs.every((r) => r.itemId === 128978));
  const equipped = plan.input.variants.filter((v) => v.change.itemId === 128978);
  assert.ok(equipped.length);
  for (const host of equipped) {
    assert.equal(host.inactiveUse, 226221);
    assert.deepEqual(host.drivers, []);
    const controls = proofs.find((r) => r.key === host.key).tarotControl;
    for (const [i, key] of [host.key + "+", "+" + host.key].entries()) {
      const score = controls[i],
        row = trace.scores[key];
      assert.deepEqual(screen.get(key), { dps: score.dps, dpsError: score.se });
      for (const k of ["n", "seed", "dps", "se"]) assert.equal(row[k], score[k]);
      assert.ok(!row.actions.some(([id, spell]) => id === 128978 || spell === 226221));
      assert.ok(!row.buffs.some(([spell]) => spell === 226221));
    }
  }
  return {
    paired: proofs.length,
    equipped: equipped.length,
    lots: counts(plan.lots.filter((l) => l.item === 128978)),
  };
}

function compareScaledLots(plan, previous, trace, screen) {
  assert.equal(plan.lots.length, previous.lots.length);
  const items = new Map();
  const added = new Set();
  for (const [index, lot] of plan.lots.entries()) {
    const old = previous.lots[index];
    if (lot.reason !== old.reason) {
      assert.equal(old.reason, "reference_mismatch");
      assert.equal(lot.reason, "admitted");
      items.set(lot.item, (items.get(lot.item) ?? 0) + 1);
      added.add(lot.key);
    }
    assert.deepEqual({ ...lot, reason: old.reason }, old);
  }
  const equipped = plan.input.variants.filter((v) => added.has(v.key));
  for (const host of equipped) {
    for (const key of [host.key + "+", "+" + host.key]) {
      const row = trace.scores[key];
      assert.deepEqual(screen.get(key), { dps: row.dps, dpsError: row.se });
    }
  }
  return {
    lots: [...items.values()].reduce((a, b) => a + b, 0),
    items: items.size,
    variants: added.size,
    equipped: equipped.map((v) => [v.change.itemId, v.level]),
  };
}

// Rebuild the eligible market after excluding inverted tuning ranges. Reuse
// only measurements from the corresponding phase of M37/M38. Never fill
// missing shortlist scores with the exhaustive branch.
async function serviceComparison(root, market, spec, baseline, previous, trial, screen, confirmed) {
  const plan = trinketPlan(market, baseline, spec, root, 1250, "service");
  assert.equal(plan.prior, previous.prior);
  const old = trinketTrial(baseline, previous);
  const checked = new Map(trial.checked);
  for (const [k, v] of old.checked) {
    if (checked.has(k)) assert.deepEqual(checked.get(k), v);
    checked.set(k, v);
  }
  const scores = new Map(confirmed);
  for (const stage of ["selected", "oracle"]) {
    for (const [k, v] of trinketScores(baseline, previous, stage, old[stage].keys)) {
      if (scores.has(k)) assert.deepEqual(scores.get(k), v);
      scores.set(k, v);
    }
  }
  const { expanded, guard, fill } = distinctBand(plan, screen);
  const measured = new Map(
    [...guard, ...fill].map((k) => {
      assert.ok(checked.has(k), k);
      return [k, checked.get(k)];
    }),
  );
  const selected = distinctFinalists(plan, expanded, measured, true);
  const { scenarios } = shortlist(plan, screen, true);
  const oracle = distinctFinalists(plan, scenarios, trial.full, false);
  const ranking = rankRings(scenarios, trial.full);
  for (const [stage, finalists] of [
    ["selected", selected],
    ["oracle", oracle],
  ]) {
    const available = new Set([...trial[stage].keys, ...old[stage].keys]);
    for (const k of finalists.keys) assert.ok(available.has(k) && scores.has(k), k);
  }
  return {
    counts: counts(plan.lots),
    states: plan.input.keys.length + plan.extra.length,
    options: plan.markets.reduce((n, m) => n + m.options, 0),
    distinct: distinctHits(plan, screen, trial.full),
    thresholds: ranking.results.map(({ direct, guarded, thresholds }) => [direct, guarded, thresholds]),
    decisions: await compareTrinketDecisions(
      market,
      plan,
      { selected, oracle, ranking, checked: measured, full: trial.full },
      scores,
    ),
  };
}

export async function auditModern(root, dir, baseline, scaled = false) {
  const market = readMarket(root);
  const reports = [];
  for (const spec of specs) {
    const holdout = scaled === "legacy" && !baseline;
    const changed = holdout ? [] : checkMetadata(root, dir, spec);
    const plan = trinketPlan(market, dir, spec, root, 1250, scaled);
    const trial = trinketTrial(dir, plan);
    for (const [key, value] of trial.checked) assert.deepEqual(value, trial.full.get(key));
    const confirmed = new Map();
    for (const stage of ["selected", "oracle"]) {
      const keys = trial[stage].keys;
      assert.deepEqual(read(dir, "trinkets-" + spec + "." + stage + "-keys.json"), keys);
      for (const [key, value] of trinketScores(dir, plan, stage, keys)) {
        if (confirmed.has(key)) assert.deepEqual(value, confirmed.get(key));
        confirmed.set(key, value);
      }
    }
    const trace = read(dir, "trinkets-" + spec + ".trace.json");
    assert.equal(trace.sha256, plan.input.sha256);
    const short = trinketScores(dir, plan, "screen");
    // M38 measured a superset including inverted ranges. Validate the archive
    // using that original input, then compare only policy-eligible controls.
    const legacy = scaled === "legacy";
    const priorDir = holdout ? dir : (baseline ?? join(root, "trinkets"));
    const archived = holdout ? null : trinketPlan(market, priorDir, spec, root, 1250, legacy);
    const previous = legacy ? trinketPlan(market, priorDir, spec, root, 1250, "service") : archived;
    const previousScreen = archived && trinketScores(priorDir, archived, "screen");
    const previousFull = archived && trinketScores(priorDir, archived, "full");
    const common = archived ? [...previous.input.keys, ...previous.extra] : [];
    assert.equal(new Set(common).size, common.length);
    if (baseline && !scaled) {
      assert.deepEqual(
        plan.lots.filter((l) => l.item !== 128978),
        previous.lots.filter((l) => l.item !== 128978),
      );
      for (const row of previous.lots.filter((l) => l.item === 128978))
        assert.equal(row.reason, "driver_unverified");
    }
    assert.equal(plan.prior, previous.prior);
    for (const key of common) {
      assert.ok(previousFull.has(key));
      assert.deepEqual(short.get(key), previousScreen.get(key), key);
      assert.deepEqual(trial.full.get(key), previousFull.get(key), key);
    }
    const decks = plan.input.variants.filter((v) => v.change.itemId === 245855);
    assert.ok(decks.length);
    for (const deck of decks) {
      assert.equal(deck.level, 220);
      assert.deepEqual(deck.drivers, [["equip", 1245001]]);
      for (const key of [deck.key + "+", "+" + deck.key]) {
        const row = trace.scores[key];
        assert.equal(row.dps, short.get(key).dps);
        assert.ok(row.buffs.some(([spell, , , uptime]) => spell === 1245025 && uptime > 0));
      }
    }
    const decisions = await compareTrinketDecisions(market, plan, trial, confirmed);
    const affected = Object.fromEntries(
      [...templates.keys()].map((id) => [id, counts(plan.lots.filter((l) => l.item === id))]),
    );
    const runs = Object.fromEntries(
      stages
        .filter((s) => !s.endsWith("-keys") && s !== "effects")
        .map((s) => [s, read(dir, "trinkets-" + spec + "." + s + ".json").simulations]),
    );
    const thresholds = trial.ranking.results.map(({ direct, guarded, thresholds }) => [
      direct,
      guarded,
      thresholds,
    ]);
    if (holdout) {
      for (const stage of ["selected", "oracle", "full", "retained-full", "trace"]) {
        const row = read(dir, "trinkets-" + spec + "." + stage + ".json");
        assert.equal(row.cacheHits, 0);
        assert.ok(row.simulations > 0);
      }
    }
    reports.push({
      spec,
      changed,
      ...(legacy
        ? { legacy: compareScaledLots(plan, previous, trace, short) }
        : scaled
          ? {
              scaled: compareScaledLots(plan, previous, trace, short),
              service: await serviceComparison(root, market, spec, baseline, previous, trial, short, confirmed),
            }
          : {}),
      ...(baseline || holdout ? { tarot: verifyTarot(dir, plan, short, trace) } : {}),
      gaps: driverGaps(market, plan, read(dir, "trinkets-" + spec + ".effects.json")),
      distinct: distinctHits(plan, short, trial.full),
      unchanged: common.length,
      affected,
      counts: counts(plan.lots),
      runs,
      cacheHits: Object.fromEntries(
        Object.keys(runs).map((stage) => [
          stage,
          read(dir, "trinkets-" + spec + "." + stage + ".json").cacheHits ?? 0,
        ]),
      ),
      markets: plan.markets.map((m) => [m.realm, m.options, m.physical, m.conflicts, m.rows.length]),
      states: plan.input.keys.length + plan.extra.length,
      checked: trial.checked.size,
      thresholds,
      stats: trial.stats,
      decisions,
    });
  }
  return reports;
}

const tarotName = "trinket-tarot.json.gz";
async function withArchive(root, name, inspect) {
  const data = JSON.parse(gunzipSync(readFileSync(join(root, name)), { maxOutputLength: 8 * 1024 * 1024 }));
  assert.equal(data.patch, patch);
  assert.deepEqual(Object.keys(data.files).sort(), [...files].sort());
  const dir = mkdtempSync(join(tmpdir(), "vidarr-trinkets-"));
  try {
    for (const file of files) writeFileSync(join(dir, file), JSON.stringify(data.files[file]));
    const refs = "trinket.references.json";
    writeFileSync(join(dir, refs), readFileSync(join(root, "trinkets", refs)));
    return await inspect(dir);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}

const scaledName = "trinket-scaled.json.gz";
function auditSnapshot(root, dir, tarot) {
  if (tarot === "holdout") return auditModern(root, dir, undefined, "legacy");
  if (tarot === "legacy")
    return withArchive(root, scaledName, (baseline) => auditModern(root, dir, baseline, "legacy"));
  if (tarot === "scaled")
    return withArchive(root, tarotName, (baseline) => auditModern(root, dir, baseline, true));
  return tarot ? withArchive(root, name, (baseline) => auditModern(root, dir, baseline)) : auditModern(root, dir);
}
function fileName(mode) {
  if (mode === "holdout") return "trinket-holdout.json.gz";
  if (mode === "legacy") return "trinket-legacy.json.gz";
  return mode === "scaled" ? scaledName : mode ? tarotName : name;
}
export function replayModern(root, tarot = false) {
  return withArchive(root, fileName(tarot), (dir) => auditSnapshot(root, dir, tarot));
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const tarot = ["legacy", "scaled", "holdout"].includes(process.argv[3])
    ? process.argv[3]
    : process.argv[3] === "tarot";
  if (process.argv[2] === "pack") {
    const dir = process.env.GILDRA_REGION_REPLAY;
    for (const spec of specs) {
      const effects = read(dir, "trinkets-" + spec + ".effects.json");
      assert.equal(
        effects.rows.some((r) => r.tarotControl),
        Boolean(tarot),
      );
    }
    await auditSnapshot(archive, dir, tarot);
    const data = { patch, files: Object.fromEntries(files.map((f) => [f, read(dir, f)])) };
    writeFileSync(join(archive, fileName(tarot)), gzipSync(JSON.stringify(data), { level: 9 }));
  }
  console.log(JSON.stringify(await replayModern(archive, tarot)));
}
