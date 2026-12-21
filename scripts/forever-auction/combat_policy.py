"""Compile a closed policy into WoWSims APL before calibration or search.

Spell ranks and tags come from the pinned level-60 warrior control. Queue
actions (tag 1) are distinct from the actual weapon strikes in the report.
"""
import re

FURY = {
    "death-wish": (12328, 0), "bloodrage": (2687, 0),
    "execute": (20662, 0), "whirlwind": (1680, 14),
    "cleave": (20569, 1), "bloodthirst": (23894, 0),
    "heroic-strike": (11567, 1), "sunder-armor": (11597, 0),
}
CONTROLS = {
    "druid-balance": ("balanceDruid", "5532220115001321--5553",
        {'moonfire': 9835, 'starfire': 9876, 'wrath': 9912}),
    "hunter-marksmanship": ("hunter", "5-0053452511522051-5",
        {'serpent-sting': 13555, 'aimed-shot': 20904, 'multi-shot': 2643, 'arcane-shot': 14287}),
    "mage-fire": ("mage", "0502052001001-55500001230133031-003",
        {'fire-blast': 10199, 'fireball': 10151, 'scorch': 10207}),
    "paladin-retribution": ("retributionPaladin", "050050002-503-05233011201301351",
        {'judgement': 20271, 'seal-of-command': 20920, 'hammer-of-wrath': 24239, 'holy-strike': 10333}),
    "priest-shadow": ("dpsPriest", "00530200103-3-50042201251312051",
        {'shadow-word-pain': 10894, 'mind-blast': 10947, 'mind-flay': 18807}),
    "rogue-combat": ("rogue", "00530320201-3200132202012321551",
        {'eviscerate': 11300, 'sinister-strike': 11294}),
    "shaman-elemental": ("elementalShaman", "5500331023001351-05500001-053",
        {'chain-lightning': 10605, 'earth-shock': 10414, 'lightning-bolt': 15208}),
    "warlock-destruction": ("warlock", "2550002013--0050355103101351",
        {'immolate': 11668, 'death-coil': 17926, 'searing-pain': 17923}),
}
BUFFS = {"leaderOfThePack", "trueshotAura", "markOfTheWild", "windfuryTotem"}
AURAS = {"flurry": 12966, "death-wish": 12328}
NUMERIC = {"rage": ("currentRage", 0, 100), "targets": ("numberTargets", 1, 8),
           "seconds": ("currentTime", 0, 600), "remaining": ("remainingTime", 0, 600),
           "stacks": ("auraNumStacks", 0, 3)}


def require(valid):
    if not valid:
        raise ValueError("Invalid or incompatible Forever combat policy")


def compare(lhs, op, value):
    return {"cmp": {"lhs": lhs, "op": op, "rhs": {"const": {"val": str(value)}}}}


def predicate(c, fury):
    require(isinstance(c, dict) and isinstance(c.get("kind"), str))
    kind = c["kind"]
    require(fury is not None or kind in ("seconds", "remaining", "phase", "targets"))
    if kind == "phase":
        require(set(c) == {"kind", "value"} and c["value"] in ("execute", "normal"))
        execute = {"isExecutePhase": {"threshold": "E20"}}
        return execute if c["value"] == "execute" else {"not": {"val": execute}}
    if kind == "buff":
        require(set(c) == {"kind", "aura", "active"} and type(c["active"]) is bool
                and isinstance(c["aura"], str) and c["aura"] in AURAS)
        require(fury[16 if c["aura"] == "flurry" else 12] != "0")
        return {"auraIsActive" if c["active"] else "auraIsInactive":
                {"auraId": {"spellId": AURAS[c["aura"]]}}}
    require(kind in NUMERIC and set(c) == {"kind", "op", "value"})
    name, low, high = NUMERIC[kind]
    require(c["op"] in ("gte", "lte") and type(c["value"]) is int and low <= c["value"] <= high)
    args = {}
    if kind == "stacks":
        require(fury[16] != "0")
        args = {"auraId": {"spellId": AURAS["flurry"]}}
    unit = "s" if kind in ("seconds", "remaining") else ""
    return compare({name: args}, "OpGe" if c["op"] == "gte" else "OpLe", str(c["value"]) + unit)


def cast(action_id, conditions=()):
    action = {"castSpell": {"spellId": action_id}}
    if conditions:
        action["condition"] = conditions[0] if len(conditions) == 1 else {"and": {"vals": conditions}}
    return {"action": action}


def compile_policy(request, policy):
    """Only modify the private copy returned by import_request."""
    require(isinstance(policy, dict) and set(policy) - {"reactionMs"} == {
        "version", "edition", "spec", "mode", "rules", "trinkets", "consumables", "buffs"})
    require(type(policy["version"]) is int and policy["version"] == 1 and
            policy["edition"] == "forever" and isinstance(policy["spec"], str)
            and policy["mode"] in ("set", "priority"))
    require(type(policy["trinkets"]) is bool and type(policy["consumables"]) is bool)
    buffs = policy["buffs"]
    require(isinstance(buffs, list) and len(buffs) <= len(BUFFS)
            and all(isinstance(b, str) and b in BUFFS for b in buffs) and len(set(buffs)) == len(buffs))
    raid = request["raid"]
    player = raid["parties"][0]["players"][0]
    if "reactionMs" in policy:
        delay = policy["reactionMs"]
        require(type(delay) is int and 10 <= delay <= 1500)
        player.update(reactionTimeMs=delay, reactionTimeMaxMs=delay)
    talents = player.get("talentsString")
    warrior = policy["spec"] == "warrior-fury"
    if warrior:
        require("dpsWarrior" in player and isinstance(talents, str)
                and re.fullmatch(r"[0-5]*-[0-5]{17}1(?:-[0-5]*)?", talents))
        fury = talents.split("-")[1]
        buttons = FURY
    else:
        require(policy["spec"] in CONTROLS)
        actor, build, spells = CONTROLS[policy["spec"]]
        require(actor in player and talents == build)
        buttons = {key: (spell, 0) for key, spell in spells.items()}
        fury = None
        if actor == "retributionPaladin":
            # The imported control charges in via a prepull group. Start the custom list in melee.
            player["distanceFromTarget"] = 5
    rules = policy["rules"]
    require(isinstance(rules, list) and 1 <= len(rules) <= len(buttons))
    selected = {}
    for rule in rules:
        require(isinstance(rule, dict) and set(rule) == {"ability", "conditions"})
        key, conditions = rule["ability"], rule["conditions"]
        require(isinstance(key, str) and key in buttons and key not in selected
                and isinstance(conditions, list) and len(conditions) <= 8)
        require(key != "death-wish" or fury[12] == "1")
        selected[key] = [predicate(c, fury) for c in conditions]

    # Rebuild from scratch. No imported groups, sequences, pre-pull casts,
    # automatic major cooldowns or secondary APL may re-enable excluded actions.
    priority = []
    if policy["consumables"]:
        priority.extend(cast({"otherId": item}) for item in
                        ("OtherActionResourcePotion", "OtherActionOffensivePotion"))
    else:
        player.pop("consumables", None)
    for buff in BUFFS:
        if buff in buffs:
            raid.setdefault("buffs", {})[buff] = True
        else:
            raid.get("buffs", {}).pop(buff, None)

    def add(key, *guards):
        if key in selected:
            spell, tag = buttons[key]
            action_id = {"spellId": spell}
            if tag:
                action_id["tag"] = tag
            priority.append(cast(action_id, [*guards, *selected[key]]))

    if policy["mode"] == "priority":
        for key in selected:
            add(key)
    elif not warrior:
        # Keep periodic effects and seals up without endlessly refreshing them.
        for key, (spell, _) in buttons.items():
            if key in ("moonfire", "shadow-word-pain", "serpent-sting", "immolate"):
                add(key, {"not": {"val": {"dotIsActive": {"spellId": {"spellId": spell}}}}})
            elif key == "seal-of-command":
                add(key, {"auraIsInactive": {"auraId": {"spellId": spell}}})
            elif key == "eviscerate":
                add(key, compare({"currentComboPoints": {}}, "OpGe", 5))
            elif key == "chain-lightning" and "lightning-bolt" in selected:
                add(key, compare({"numberTargets": {}}, "OpGt", 1))
            else:
                add(key)
    else:
        # Project the public Fury control onto the selected techniques.
        # Do not gate a filler on cooldowns of abilities no longer selected.
        multi = compare({"numberTargets": {}}, "OpGt", 1)
        add("sunder-armor", compare({"auraNumStacks": {"auraId": {"spellId": 11597},
            "sourceUnit": {"type": "CurrentTarget"}}}, "OpLt", 5))
        add("death-wish", {"multipleCdUsages": {"alignCdEnd": True,
            "offset": {"const": {"val": "0ms"}}, "targetSpellId": {"spellId": 12328}}})
        add("whirlwind", multi)
        add("execute", {"isExecutePhase": {"threshold": "E20"}})
        add("whirlwind")
        add("cleave", multi, compare({"currentRage": {}}, "OpGe", 25))
        add("bloodthirst")
        add("heroic-strike", compare({"currentRage": {}}, "OpGe", 40))
        add("bloodrage", compare({"currentRage": {}}, "OpLt", 90))
    player["rotation"] = {"type": "TypeAPL", "priorityList": priority}
    if policy["trinkets"]:
        priority[0]["notes"] = TRINKET_POLICY
        bind_trinkets(player)


TRINKET_POLICY = "Gildra Gear v1: use equipped trinkets"
TRINKET_ACTION = "Gildra Gear v1: equipped item"


def bind_trinkets(player):
    """Bind the two actual slots after each gear substitution. Never automate class cooldowns."""
    rotation = player.get("rotation") or {}
    rows = rotation.get("priorityList") or []
    if not rows or rows[0].get("notes") not in (TRINKET_ACTION, TRINKET_POLICY):
        return
    start = 0
    while start < len(rows) and rows[start].get("notes") == TRINKET_ACTION:
        start += 1
    if start >= len(rows) or rows[start].get("notes") != TRINKET_POLICY:
        return
    # A passive item has no APL action. WoWSims skips unknown item casts.
    ids = dict.fromkeys((item or {}).get("id") for item in player["equipment"]["items"][12:14])
    actions = [dict(cast({"itemId": item}), notes=TRINKET_ACTION) for item in ids if item]
    player["rotation"] = dict(rotation, priorityList=actions + rows[start:])
