// Diagnostic only. One reference socket and the bare measurements are
// available to the estimator. All other gem measurements are held out.
import assert from "node:assert/strict";

const hostKey = (items) =>
  items
    .map((o) => o.variantKey)
    .sort()
    .join("+");
const order = (field) => (a, b) => b[field] - a[field] || a.cost - b.cost || a.id.localeCompare(b.id);

export function screenSockets(rows, mode, rule) {
  assert.ok(["add", "multiply"].includes(rule));
  const unique = new Map();
  for (const row of rows) {
    const host = hostKey(row.items);
    const id = host + "/" + row.gem;
    if (!unique.has(id) || row.cost < unique.get(id).cost) unique.set(id, { ...row, host, id });
  }
  const bare = new Map([...unique.values()].filter((r) => !r.gem).map((r) => [r.host, r]));
  const baseline = bare.get("").dps;
  // Pick the socket by its bare price, without inspecting its damage.
  const anchor =
    mode === "equipped"
      ? ""
      : [...unique.values()]
          .filter((r) => r.gem && r.items.length === 1)
          .sort((a, b) => bare.get(a.host).cost - bare.get(b.host).cost || a.host.localeCompare(b.host))[0].host;
  const samples = new Map(
    [...unique.values()].filter((r) => r.host === anchor && r.gem).map((r) => [r.gem, r.dps]),
  );
  const control = bare.get(anchor).dps;
  const predictions = [];
  for (const { id, host, gem, cost } of unique.values()) {
    if (!cost) continue;
    const plain = bare.get(host).dps;
    const effect = samples.get(gem);
    const prediction = !gem
      ? plain
      : host === anchor
        ? effect
        : rule === "multiply"
          ? plain * (effect / control)
          : plain + (effect - control);
    assert.ok(Number.isFinite(prediction));
    predictions.push({ id, cost, prediction, heldOut: !!gem && host !== anchor });
  }
  const errors = predictions
    .filter((r) => r.heldOut)
    .map((r) => {
      const actual = unique.get(r.id).dps;
      const delta = Math.abs(actual - r.prediction);
      return { relative: (100 * delta) / actual, gain: (100 * delta) / baseline };
    });
  // A price tie must enter the budget before ranking. One variant gets
  // one place, even if several auctions sell that same variant.
  const sorted = predictions.sort((a, b) => a.cost - b.cost);
  let prices = 0,
    first = 0,
    hit = 0,
    worstLoss = 0,
    maxExtra = 0;
  let winner;
  const top = [];
  for (const [i, p] of sorted.entries()) {
    const r = unique.get(p.id);
    if (!winner || order("dps")(r, winner) < 0) winner = r;
    top.push(p);
    top.sort(order("prediction"));
    top.length = Math.min(5, top.length);
    if (sorted[i + 1]?.cost === p.cost) continue;
    prices++;
    const [best] = top.map((row) => unique.get(row.id)).sort(order("dps"));
    if (unique.get(top[0].id).dps === winner.dps && top[0].cost === winner.cost) first++;
    if (best.dps === winner.dps && best.cost === winner.cost) hit++;
    maxExtra = Math.max(maxExtra, top.filter((t) => t.heldOut).length);
    worstLoss = Math.max(
      worstLoss,
      (100 * (Math.max(baseline, winner.dps) - Math.max(baseline, best.dps))) / baseline,
    );
  }
  return {
    mode,
    rule,
    bare: bare.size,
    samples: samples.size,
    heldOut: errors.length,
    prices,
    first,
    hit,
    maxExtra,
    worstLoss,
    mae: errors.reduce((s, row) => s + row.gain, 0) / errors.length,
    maxError: Math.max(...errors.map((r) => r.relative)),
  };
}
