//! Warrior class entries with no outgoing DPS effect in the stationary
//! single-target control at 18428cd. No travel, interrupts, incoming damage,
//! health-based rewards, equipment effects or scripted defensive actions.
//! The evidence and the deliberately excluded cases live in
//! data/fury_class_utility.csv and docs/gildra-engine/fury-class-utility.md.
//! Do not reuse this predicate for a movement, tank or healing policy.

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

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{
        armor::Armor,
        fury::{equipped::ItemStats, priority::Branch, rotation::Grid, Fury},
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
                    "impending_victory"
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

    #[test]
    fn both_sides_of_each_utility_choice_preserve_the_stationary_law() {
        let choices = [(112210, 112211), (134213, 134214), (134254, 136627)];
        for (a, b) in choices {
            assert!(matches!(Fury::new(&[(a, 1), (b, 1)]), Err(Error::Choice)));
        }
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
        for branch in [Branch::Slayer, Branch::Thane] {
            let mut base = vec![(112182, 1), (112261, 1), (112265, 1), (112277, 1)];
            if branch == Branch::Thane {
                base.push((112205, 1)); // Crackling Thunder must preserve damage in melee.
            }
            let solve = |entries: &[(u32, u8)]| {
                Fury::new(entries)
                    .unwrap()
                    .rotation(
                        branch,
                        "pandaren",
                        std::slice::from_ref(&gear),
                        false,
                        [&weapon; 2],
                        Armor::RAID_90,
                        Grid::Five,
                    )
                    .unwrap()
            };
            let reference = solve(&base);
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
                let result = solve(&build);
                assert_eq!(result.states, reference.states);
                assert_eq!(result.transitions, reference.transitions);
                assert_eq!(result.generated, reference.generated);
                assert_eq!(result.spent, reference.spent);
                assert_eq!(result.enrage_uptime, reference.enrage_uptime);
                assert_eq!(result.clap_dps, reference.clap_dps);
                assert_eq!(result.dps, reference.dps);
            }
        }
    }
}
