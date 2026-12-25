/** Registration evidence from the exact post-bonus item in SimC 18428cd.
 * A registered handler still needs combat validation. */
export type NativeEffectTrace = {
  spells: { spellId: number; trigger: number; group: number; cooldownMs: number; groupCooldownMs: number }[];
  handlers: { spellId: number; triggerSpellId: number; kind: number; source: number }[];
};
export type NativeEffectStatus = "empty" | "registered" | "missing" | "unmatched" | "unknown";

// unique_gear_midnight.cpp switches these equip drivers to the triggered RPPM spell.
const rppm = new Map([
  [1244238, 1259213],
  [1245001, 1245012],
  [1245051, 1244332],
  [1244254, 1244253],
  [1245050, 1252457],
  // unique_gear_thewarwithin.cpp, Darkmoon Deck: Radiance.
  [463108, 454559],
]);

export function nativeEffectStatus(
  row: {
    nativeNoItemEffects?: boolean;
    nativeItemEffectsV1?: NativeEffectTrace;
  },
  engine: string,
): NativeEffectStatus {
  const trace = row.nativeItemEffectsV1;
  if (row.nativeNoItemEffects === true) return trace === undefined ? "empty" : "unknown";
  if (
    engine !== "SimulationCraft 1210-01 · 18428cd" ||
    !trace ||
    !Array.isArray(trace.spells) ||
    !Array.isArray(trace.handlers) ||
    !trace.spells.length ||
    trace.spells.length > 64 ||
    trace.handlers.length > 64
  )
    return "unknown";
  const remaining = trace.handlers.slice();
  for (const spell of trace.spells) {
    if (
      !spell ||
      !Number.isSafeInteger(spell.spellId) ||
      spell.spellId <= 0 ||
      ![0, 1, 2, 4, 5, 6].includes(spell.trigger)
    )
      return "unknown";
    if (spell.trigger > 1) return "unmatched";
    // DBC on-use=0, on-equip=1. special_effect_e uses the reverse order.
    const index = remaining.findIndex(
      (h) =>
        h?.source === 0 &&
        h.kind === 1 - spell.trigger &&
        (h.spellId === spell.spellId ||
          (spell.trigger === 1 && rppm.has(spell.spellId) && rppm.get(spell.spellId) === h.spellId)),
    );
    if (index < 0) return remaining.length ? "unmatched" : "missing";
    remaining.splice(index, 1);
  }
  return remaining.length ? "unmatched" : "registered";
}
