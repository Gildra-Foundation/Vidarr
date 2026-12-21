/** Persist semantic choices, never engine expressions or untrusted spell IDs.
 * An absent policy preserves the engine/imported rotation and its preparation. */
export type CombatCondition =
  | { kind: "rage" | "targets" | "seconds" | "remaining" | "stacks" | "health"; op: "gte" | "lte"; value: number }
  | { kind: "phase"; value: "execute" | "normal" }
  | { kind: "buff"; aura: string; active: boolean };

export type CombatRule = { ability: string; conditions: CombatCondition[] };
export type CombatPolicy = {
  version: 1;
  edition: "forever" | "retail";
  spec: string;
  mode: "set" | "priority";
  rules: CombatRule[];
  trinkets: boolean;
  consumables: boolean;
  buffs: string[];
};

export type CombatAbility = {
  key: string;
  spell: number;
  icon: string;
  name: { en: string; ru: string };
  talent?: { tree: number; index: number };
  cooldown?: boolean;
};
