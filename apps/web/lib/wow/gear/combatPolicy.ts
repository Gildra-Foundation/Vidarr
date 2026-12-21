import retailCatalog from "../../../../../backend/internal/rotationlab/gear_actions.json";
import {foreverControls} from "./foreverControls";
export const retailControls:Record<string,{key:string;spell:number;talentNode?:number;baseSpell?:number;generator?:string;en:string;ru:string;icon:string}[]>=retailCatalog;
/** Persist semantic choices, never engine expressions or untrusted spell IDs.
 * An absent policy preserves the engine/imported rotation and its preparation. */
export type CombatCondition =
  | { kind: "rage" | "targets" | "seconds" | "remaining" | "stacks" | "health"; op: "gte" | "lte"; value: number }
  | { kind: "phase"; value: "execute" | "normal" }
  | { kind: "buff"; aura: string; active: boolean };

// Adapters AND the conditions of one action. Only flag contradictions that
// hold for every encounter. A target count or time gate may be intentional.
export function conflictingConditions(conditions: readonly CombatCondition[]) {
  return conditions.some((left,i)=>conditions.slice(i+1).some(right=>{
    if(left.kind==="buff")return right.kind==="buff"&&left.aura===right.aura&&left.active!==right.active;
    if(left.kind==="phase")return right.kind==="phase"&&left.value!==right.value;
    if(!("op" in right)||right.kind!==left.kind||right.op===left.op)return false;
    return left.op==="gte"?left.value>right.value:right.value>left.value;
  }));
}

export type CombatRule = { ability: string; conditions: CombatCondition[] };
export type CombatPolicy = {
  version: 1;
  edition: "forever" | "retail";
  spec: string;
  mode: "set" | "priority";
  rules: CombatRule[];
  reactionMs?: number;
  queueLagMs?: 50 | 150 | 300;
  invulnerableSeconds?: 3 | 6 | 10;
  movementYards?: 14 | 28 | 42;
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

export const policyAbilities = {
  forever: ["death-wish", "bloodrage", "execute", "whirlwind", "cleave", "bloodthirst", "heroic-strike", "sunder-armor"],
  retail: ["recklessness", "avatar", "rampage", "execute", "bloodthirst", "raging-blow", "whirlwind"],
};
export const policyBuffs = {
  forever: ["leaderOfThePack", "trueshotAura", "markOfTheWild", "windfuryTotem"],
  retail: ["raid"],
};
export const policyAuras = {
  forever: ["flurry", "death-wish"], retail: ["enrage", "recklessness", "avatar"],
};
export const policySpec = { forever: "warrior-fury", retail: "fury-warrior" };
export type Edition = keyof typeof policySpec;
export function supportedPolicy(edition:Edition,spec:unknown):spec is string {
  return typeof spec==="string"&&(spec===policySpec[edition] || Object.hasOwn(edition==="forever"?foreverControls:retailControls,spec));
}
// Only the Forever Fury tree encodes these two talents in a fixed position.
export function availableAuras(edition:Edition,talents?:string){
  if(edition!=="forever"||!talents)return policyAuras[edition];
  const tree=talents.split("-")[1]??"";
  return policyAuras.forever.filter(key=>key==="flurry"?Number(tree[16])>0:tree[12]==="1");
}
// Incomplete drafts must remain readable so editing a saved rotation can
// restore its resource source without an implicit change of priorities.
export function missingGenerator(policy?:CombatPolicy) {
  if(policy?.edition!=="retail" || !Object.hasOwn(retailControls,policy.spec))return;
  const catalog=retailControls[policy.spec];
  const selected=new Set(policy.rules.map(r=>r.ability));
  return catalog.find(b=>b.generator && selected.has(b.key) && !selected.has(b.generator))?.generator;
}

export function incompatibleTalents(policy?:CombatPolicy,talents?:string,unavailable?:readonly string[]){
  if(policy?.edition==="retail")return policy.rules.some(r=>unavailable?.includes(r.ability));
  if(!policy||policy.spec!=="warrior-fury"||!talents)return false;
  const auras=availableAuras("forever",talents);
  return policy.rules.some(r=>r.ability==="death-wish"&&!auras.includes("death-wish") ||
    r.conditions.some(c=>c.kind==="buff"&&!auras.includes(c.aura) || c.kind==="stacks"&&!auras.includes("flurry")));
}
export type CombatSetup = {
  combatPolicy?: CombatPolicy;
  encounter?: {scenario: "single-target" | "aoe" | "execute"; fightLengthSeconds: number; targets: number};
};
export type CombatProfile = CombatSetup & {id: string; name: string};
export type CombatLibrary = {revision: string; profiles: CombatProfile[]};

function check(ok: unknown): asserts ok {
  if (!ok) throw new Error("invalid_plan_request");
}
function fields(value:unknown, keys:string): asserts value is Record<string,unknown> {
  check(value && typeof value==="object" && !Array.isArray(value) &&
    Object.keys(value).sort().join(" ")===keys.split(" ").sort().join(" "));
}
function condition(raw:unknown, edition:Edition): CombatCondition {
  check(raw && typeof raw==="object" && "kind" in raw);
  const value = raw as Record<string,unknown>;
  const kind=value.kind;
  if (kind==="phase") {
    fields(value,"kind value");
    check(edition==="forever" && (value.value==="execute" || value.value==="normal"));
    return {kind,value:value.value};
  }
  if (kind==="buff") {
    fields(value,"kind aura active");
    check(typeof value.aura==="string" && policyAuras[edition].includes(value.aura) && typeof value.active==="boolean");
    return {kind,aura:value.aura,active:value.active};
  }
  fields(value,"kind op value");
  check(kind==="rage" || kind==="targets" || kind==="seconds" || kind==="remaining" ||
    (kind==="health" && edition==="retail") || (kind==="stacks" && edition==="forever"));
  const max={rage:100, targets:8, seconds:600, remaining:600, health:100, stacks:3}[kind];
  check((value.op==="gte" || value.op==="lte") && typeof value.value==="number" &&
    Number.isInteger(value.value) && value.value >= (kind==="targets"?1:0) && value.value<=max);
  return {kind,op:value.op,value:value.value};
}

export function supportsRaidTiming(edition:Edition,spec:string) {
  return edition==="retail"&&(spec==="fury-warrior"||spec==="fire-mage");
}

export function parseCombatPolicy(raw:unknown, edition:Edition):CombatPolicy {
  const has=(key:string)=>!!raw&&typeof raw==="object"&&Object.hasOwn(raw,key);
  const delay=has("reactionMs"),queued=has("queueLagMs"),moving=has("movementYards"),immune=has("invulnerableSeconds");
  fields(raw,"version edition spec mode rules trinkets consumables buffs"+
    (delay?" reactionMs":"")+(moving?" movementYards":"")+(queued?" queueLagMs":"")+(immune?" invulnerableSeconds":""));
  if(delay)check(edition==="forever" && typeof raw.reactionMs==="number"&&Number.isInteger(raw.reactionMs)&&raw.reactionMs>=10&&raw.reactionMs<=1500);
  check(supportedPolicy(edition,raw.spec));
  const lag=raw.queueLagMs;
  if(queued)check(supportsRaidTiming(edition,raw.spec)&&(lag===50||lag===150||lag===300));
  const seconds=raw.invulnerableSeconds;
  if(immune)check(!moving&&supportsRaidTiming(edition,raw.spec)&&(seconds===3||seconds===6||seconds===10));
  const yards=raw.movementYards;
  if(moving)check(supportsRaidTiming(edition,raw.spec)&&(yards===14||yards===28||yards===42));
  const control=edition==="forever"?foreverControls[raw.spec]:undefined;
  const additional=raw.spec!==policySpec[edition];
  const abilities=control?Object.keys(control.actions):additional?retailControls[raw.spec].map(b=>b.key):policyAbilities[edition];
  check(raw.version===1 && raw.edition===edition &&
    (raw.mode==="priority" || raw.mode==="set") && typeof raw.trinkets==="boolean" && typeof raw.consumables==="boolean");
  check(Array.isArray(raw.buffs) && raw.buffs.length<=policyBuffs[edition].length &&
    raw.buffs.every(b=>policyBuffs[edition].includes(b)) && new Set(raw.buffs).size===raw.buffs.length);
  check(Array.isArray(raw.rules) && raw.rules.length>0 && raw.rules.length<=abilities.length);
  const rules=raw.rules.map(rule=>{
    fields(rule,"ability conditions");
    check(typeof rule.ability==="string" && abilities.includes(rule.ability) &&
      Array.isArray(rule.conditions) && rule.conditions.length<=8);
    const conditions=rule.conditions.map(c=>condition(c,edition));
    if(additional)check(conditions.every(c=>["targets","seconds","remaining",edition==="forever"?"phase":"health"].includes(c.kind)));
    return {ability:rule.ability,conditions};
  });
  check(new Set(rules.map(r=>r.ability)).size===rules.length);
  if(raw.mode==="set")rules.sort((a,b)=>abilities.indexOf(a.ability)-abilities.indexOf(b.ability));
  return {...(queued?{queueLagMs:lag as CombatPolicy["queueLagMs"]}:{}),
    ...(immune?{invulnerableSeconds:seconds as CombatPolicy["invulnerableSeconds"]}:{}),
    ...(moving?{movementYards:yards as CombatPolicy["movementYards"]}:{}),...(delay?{reactionMs:Number(raw.reactionMs)}:{}),version:1,edition,spec:raw.spec,mode:raw.mode,rules,trinkets:raw.trinkets,
    consumables:raw.consumables,buffs:[...raw.buffs].sort()};
}
