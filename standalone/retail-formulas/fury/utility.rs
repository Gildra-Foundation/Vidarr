//! Warrior, Fury and Slayer entries with no outgoing DPS effect in the stationary
//! single-target control at 18428cd. No travel, interrupts, incoming damage,
//! health-based rewards, equipment effects or scripted defensive actions.
//! The evidence and the deliberately excluded cases live in
//! data/fury_class_utility.csv and docs/gildra-engine/fury-class-utility.md.
//! For Fury and Slayer see docs/gildra-engine/fury-defensive.md.
//! Do not reuse these predicates for a movement, tank or healing policy.

pub(super) fn neutral_in_control(entry: u32) -> bool {
    match entry {
        // Health, healing and leech cannot change the action choice or damage.
        112188 | 112190 | 112217 | 112238 | 136626 => true,
        // Stationary melee, no repeat gap closer or additional targets.
        112206 | 112219 | 112241 | 112249 | 118853 => true,
        // No spell to reflect, control effect to break, or ally to protect.
        112210 | 112211 | 112253 | 134213 | 134214 | 134254 | 136627 => true,
        // No finite-duration shout contributes to the stationary control.
        134225 => true,
        _ => false,
    }
}

// These are potentially damaging actions or modifiers. Their use is
// unreachable on this APL in stationary melee, *not* a zero coefficient.
pub(super) fn inactive_on_list(entry: u32, berserker_stance: bool, bladestorm: bool) -> bool {
    match entry {
        // Impending Victory, Heroic Leap, Shattering/Wrecking Throw,
        // Shockwave, Champion’s Spear and Javelineer (range at melee).
        112183 | 112208 | 112214 | 112215 | 112242 | 112247 | 136625 => true,
        // The precombat list activates Berserker Stance. No switch to
        // Defensive Stance can occur in either stationary priority list.
        114644 => berserker_stance,
        // Storm Bolt only appears during Bladestorm. Honed Reflexes
        // also affects interrupts, but the control has no enemy cast.
        112198 | 118850 => !bladestorm,
        _ => false,
    }
}

// Incoming-damage reduction, self-healing and the lethal-hit trigger.
// Warpaint affects only Enrage effect 3, not its offensive effects.
pub(super) fn fury_defensive(entry: u32) -> bool {
    matches!(entry, 112263 | 112264 | 136890 | 136450)
}

// The caller must enforce the Slayer list and Slayer's Dominance. M70
// marks all three NYI. Their documented movement and healing effects have
// no feedback in this specific stationary law.
pub(super) fn slayer_utility(entry: u32) -> bool {
    matches!(entry, 117392 | 123408 | 117410)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{
        armor::Armor,
        fury::{
            analytical::Failure,
            equipped::ItemStats,
            priority::Branch,
            rotation::{Grid, RotationRates},
            Fury,
        },
        spell,
        stock::Weapon,
        talent, Error,
    };
    use std::collections::BTreeSet;

    #[test]
    fn catalog_matches_class_data_and_only_neutral_rows_pass() {
        let mut audited = BTreeSet::new();
        let mut counts = [0; 3];
        for line in include_str!("../data/fury_class_utility.csv")
            .lines()
            .skip(1)
        {
            let mut fields = line.splitn(5, ',');
            let entry = fields.next().unwrap().parse::<u32>().unwrap();
            let t = talent(entry).unwrap();
            assert!(audited.insert(entry));
            assert!(t.tree == 1 && t.specs.contains(&72));
            assert_eq!(t.spell, fields.next().unwrap().parse::<u32>().unwrap());
            assert_eq!(t.name, fields.next().unwrap());
            let status = fields.next().unwrap();
            assert!(!fields.next().unwrap().is_empty());
            counts[match status {
                "neutral" => 0,
                "inactive_apl" => 1,
                "separate" => 2,
                _ => panic!("unexpected status {status}"),
            }] += 1;
            assert_eq!(neutral_in_control(entry), status == "neutral", "{}", t.name);
            assert_eq!(
                inactive_on_list(entry, true, true),
                status == "inactive_apl",
                "{}",
                t.name
            );
        }
        assert_eq!(counts, [18, 8, 6]);
        for t in crate::TALENTS {
            if neutral_in_control(t.entry) {
                assert!(audited.contains(&t.entry));
                assert_eq!(t.ranks, 1);
            }
        }
        assert!(!neutral_in_control(0));
    }

    #[test]
    fn stationary_guards_still_match_the_fury_apl() {
        let mut relevant = Vec::new();
        for row in include_str!("../apl.tsv")
            .lines()
            .filter(|s| s.starts_with("72\t"))
        {
            let cells: Vec<_> = row.split('\t').collect();
            let action = cells[4];
            // If previously unused buttons enter the APL, revisit the scope.
            assert!(
                !matches!(
                    action,
                    "enraged_regeneration"
                        | "impending_victory"
                        | "rallying_cry"
                        | "berserker_rage"
                        | "berserker_shout"
                        | "shattering_throw"
                        | "wrecking_throw"
                        | "shockwave"
                        | "champions_spear"
                        | "defensive_stance"
                        | "spell_reflection"
                        | "interpose"
                        | "intervene"
                        | "battle_shout"
                        | "intimidating_shout"
                        | "piercing_howl"
                ),
                "{row}"
            );
            if matches!(action, "charge" | "heroic_leap" | "pummel" | "storm_bolt") {
                relevant.push((cells[2], action, cells[5]));
            }
        }
        assert_eq!(
            relevant,
            [
                ("default", "charge", "if=time<=0.5|movement.distance>5"),
                (
                    "default",
                    "heroic_leap",
                    "if=(raid_event.movement.distance>25&raid_event.movement.in>45)"
                ),
                ("default", "pummel", "if=target.debuff.casting.react"),
                ("slayer", "storm_bolt", "if=buff.bladestorm.up"),
                ("slayer_aoe", "storm_bolt", "if=buff.bladestorm.up"),
            ]
        );
    }

    fn solve(branch: Branch, entries: &[(u32, u8)]) -> Result<RotationRates, Failure> {
        let weapon = Weapon {
            min: 300.,
            max: 420.,
            speed: 3.6,
            dps: 100.,
        };
        let gear = ItemStats {
            strength: 1300.,
            ratings: [600., 1000., 1000., 100.],
            ..Default::default()
        };
        Fury::new(entries).unwrap().rotation(
            branch,
            "pandaren",
            &[gear],
            false,
            [&weapon; 2],
            Armor::RAID_90,
            Grid::Five,
        )
    }

    fn assert_same_law(reference: &RotationRates, result: &RotationRates) {
        assert_eq!(result.states, reference.states);
        assert_eq!(result.transitions, reference.transitions);
        assert_eq!(result.generated, reference.generated);
        assert_eq!(result.spent, reference.spent);
        assert_eq!(result.enrage_uptime, reference.enrage_uptime);
        assert_eq!(result.clap_dps, reference.clap_dps);
        assert_eq!(result.dps, reference.dps);
        assert_eq!(result.slayer_per_second, reference.slayer_per_second);
        assert_eq!(result.bloodthirst_dps, reference.bloodthirst_dps);
    }

    #[test]
    fn both_sides_of_each_utility_choice_preserve_the_stationary_law() {
        let choices = [(112210, 112211), (134213, 134214), (134254, 136627)];
        for (a, b) in choices {
            assert!(matches!(Fury::new(&[(a, 1), (b, 1)]), Err(Error::Choice)));
        }
        for branch in [Branch::Slayer, Branch::Thane] {
            let mut base = vec![(112182, 1), (112261, 1), (112265, 1), (112277, 1)];
            if branch == Branch::Thane {
                base.push((112205, 1)); // Crackling Thunder must preserve damage in melee.
            }
            let reference = solve(branch, &base).unwrap();
            assert!(reference.dps > 0.);
            for alternate in [false, true] {
                let mut build = base.clone();
                build.extend(
                    crate::TALENTS
                        .iter()
                        .filter(|t| neutral_in_control(t.entry) && !t.choice)
                        .map(|t| (t.entry, 1)),
                );
                build.extend(choices.map(|(a, b)| (if alternate { b } else { a }, 1)));
                let result = solve(branch, &build).unwrap();
                assert_same_law(&reference, &result);
            }
        }
    }

    #[test]
    fn unavailable_buttons_have_no_damage_or_resource_feedback() {
        for branch in [Branch::Slayer, Branch::Thane] {
            let base = [(112182, 1), (112261, 1), (112265, 1), (112277, 1)];
            let reference = solve(branch, &base).unwrap();
            for throw in [112214, 112215] {
                let mut selected = base.to_vec();
                selected.extend(
                    [
                        112183, 112208, throw, 112242, 112247, 136625, 114644, 112198, 118850,
                    ]
                    .map(|id| (id, 1)),
                );
                let result = solve(branch, &selected).unwrap();
                assert_same_law(&reference, &result);
            }
            assert!(matches!(
                solve(branch, &[(114644, 1)]),
                Err(Failure::UnsupportedTalent(114644))
            ));
        }
        // Neither the Storm Bolt cooldown nor its damage may be silently
        // omitted once a future policy implements Bladestorm.
        for id in [112198, 118850] {
            assert!(inactive_on_list(id, true, false));
            assert!(!inactive_on_list(id, true, true));
        }
        assert!(!inactive_on_list(114644, false, false));
        assert!(!inactive_on_list(137472, true, false));
        assert!(matches!(
            Fury::new(&[(112214, 1), (112215, 1)]),
            Err(Error::Choice)
        ));
    }

    #[test]
    fn defensive_links_target_only_incoming_damage_and_healing() {
        for (entry, id, tree, hero) in [
            (112263, 208154, 2, 0),
            (112264, 184364, 2, 0),
            (136890, 383468, 2, 0),
            (136450, 1265361, 2, 0),
            (117392, 444776, 3, 60),
            (123408, 444777, 3, 60),
            (117410, 444770, 3, 60),
        ] {
            let t = talent(entry).unwrap();
            assert_eq!((t.spell, t.tree, t.hero, t.ranks), (id, tree, hero, 1));
            assert!(t.specs.contains(&72));
            assert_eq!(fury_defensive(entry), tree == 2);
            assert_eq!(slayer_utility(entry), tree == 3);
            assert!(!neutral_in_control(entry));
        }
        let warpaint = &spell(208154).unwrap().effects[0];
        assert_eq!(warpaint.targets, &[184362]);
        assert!(warpaint.title.contains("Spell Effect 3"));
        let enrage = &spell(184362).unwrap().effects[2];
        assert_eq!((enrage.index, enrage.id), (3, 737717));
        assert!(enrage.title.contains("Damage Taken"));
        let regen = spell(184364).unwrap().effects;
        assert!(regen[0].title.contains("Damage Taken"));
        assert_eq!(regen[1].targets, &[117313]);
        assert!(spell(117313).unwrap().effects[0]
            .title
            .contains("Direct Heal"));
        let duration = &spell(383468).unwrap().effects[0];
        assert_eq!(duration.targets, &[184364]);
        assert!(duration.title.contains("Spell Duration"));
        assert!(spell(1265361).unwrap().effects[0]
            .title
            .contains("Absorb Overkill"));
    }

    #[test]
    fn defensive_and_slayer_choices_preserve_damage_and_resources() {
        for branch in [Branch::Slayer, Branch::Thane] {
            let mut base = vec![(112182, 1), (112261, 1), (112265, 1), (112277, 1)];
            if branch == Branch::Slayer {
                base.push((117411, 1));
            }
            let reference = solve(branch, &base).unwrap();
            assert!(reference.enrage_uptime > 0. && reference.bloodthirst_dps > 0.);
            let mut build = base;
            build.extend([(112263, 1), (112264, 1), (136890, 1), (136450, 1)]);
            assert_same_law(&reference, &solve(branch, &build).unwrap());
            if branch == Branch::Slayer {
                assert!(reference.slayer_per_second > 0.);
                for choice in [117392, 123408] {
                    let mut with_choice = build.clone();
                    with_choice.extend([(choice, 1), (117410, 1)]);
                    assert_same_law(&reference, &solve(branch, &with_choice).unwrap());
                }
            }
        }
        assert!(matches!(
            Fury::new(&[(117392, 1), (123408, 1)]),
            Err(Error::Choice)
        ));
    }

    #[test]
    fn slayer_utility_requires_its_list_and_dominance() {
        for id in [117392, 123408, 117410] {
            let mut base = vec![(112261, 1), (112265, 1), (112277, 1), (id, 1)];
            assert!(
                matches!(solve(Branch::Slayer,&base),Err(Failure::UnsupportedTalent(t)) if t==id)
            );
            // Put the utility talent before Dominance to verify rejection
            // by the utility guard itself even when Dominance is present.
            base.push((117411, 1));
            assert!(
                matches!(solve(Branch::Thane,&base),Err(Failure::UnsupportedTalent(t)) if t==id)
            );
        }
    }
}
