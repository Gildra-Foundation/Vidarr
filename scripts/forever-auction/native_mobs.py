"""Bind a single-target ForeverSims comparison to its reviewed creature type."""

# WoWSims proto/common.proto and ForeverSims engine-rs/data/engine_data.json.
TYPES = {1:"Beast", 2:"Demon", 3:"Dragonkin", 4:"Elemental", 6:"Humanoid", 8:"Undead"}


def targeted(profile, engine, creature):
    if type(creature) is not int or creature not in TYPES:
        raise ValueError("Unverified target type")
    boss=TYPES[creature].lower()
    if engine=="spec" and profile.get("targets")==1:
        return profile|dict(boss_type=boss)
    if engine!="paladin" or profile.get("spec")!="retribution":
        raise ValueError("Expected a single-target native preset")
    # The paladin bridge replaces each top-level profile field. Supply the
    # whole retribution encounter from the pinned engine-rs/src/paladin.rs.
    return profile|dict(encounter=dict(preset_name="Patchwerk (120-second single-target model)",
        targets=1.0,enemies=1,enemy_swing=2.0,enemy_damage_min=2700.0,enemy_damage_max=3300.0,
        target_level=63.0,target_armor=3731.0,boss_type=boss,enemy_crit_chance=0.05,
        enemy_crit_multiplier=2.0,target_physical_mitigation=0.3,heal_amount=2500.0,
        heal_interval=2.0,incoming_enabled=False))
