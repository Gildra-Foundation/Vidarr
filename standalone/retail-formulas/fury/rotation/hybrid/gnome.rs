//! Both 1% haste races on the same gear. Their rage limits differ.
use super::{reuse::Key, Branch, Fury, Rage, Resolution, Weapon};
use crate::{armor::Armor, fury::rotation::Grid};

const HAND: Weapon = Weapon {
    min: 300.,
    max: 420.,
    speed: 3.6,
    dps: 100.,
};

#[test]
fn same_speed_never_collapses_rage_limits() {
    for level in [81, 90] {
        for extra in [false, true] {
            let mut talents = vec![(112261, 1), (112265, 1), (112277, 1), (112281, 1)];
            if extra {
                talents.push((112245, 1));
            }
            let f = Fury::at_level(&talents, level).unwrap();
            let key = |race| {
                Key::new(
                    &f,
                    race,
                    &[],
                    false,
                    [&HAND; 2],
                    Armor::RAID_90.into(),
                    Grid::Exact.into(),
                    false,
                )
                .unwrap()
            };
            assert!(key("gnome") != key("goblin"));
            assert!(key("gnome").slayer() != key("goblin").slayer());
            let haste = |race| f.precombat(race, &[], false).unwrap().attack_haste;
            assert_eq!(haste("gnome"), haste("goblin"));
            assert!((haste("gnome") * 1.01 - 1.).abs() < 1e-14);

            for (race, expected) in [
                ("gnome", if extra { 136. } else { 105. }),
                ("goblin", if extra { 130. } else { 100. }),
            ] {
                let cap = Rage::from_points(expected).unwrap();
                for branch in [Branch::Thane, Branch::Slayer] {
                    for (variable, rage) in
                        [(true, Grid::Exact), (false, Grid::Two), (false, Grid::Five)]
                    {
                        let prepare = f
                            .model_factory_timed(
                                branch,
                                race,
                                &[],
                                false,
                                [&HAND; 2],
                                Armor::RAID_90.into(),
                                Resolution {
                                    rage,
                                    weapon_bins: 24,
                                },
                                None,
                                crate::fury::rotation::TableMode::normal(variable),
                            )
                            .unwrap();
                        for recklessness in [false, true] {
                            let model = prepare(recklessness, false, 0).unwrap();
                            assert_eq!(model.rage.cap(), cap);
                            let full = model
                                .rage
                                .balance(cap, Rage::default(), Rage::from_points(0.05).unwrap())
                                .unwrap()
                                .unwrap();
                            assert_eq!(full.remaining, cap);
                            assert_eq!(full.wasted.points(), 0.05);
                            let projected = model.grid.project(full.remaining);
                            assert!(projected.contains(&(cap, 1.)));
                            assert_eq!(projected[0].1 + projected[1].1, 1.);
                        }
                    }
                }
            }
        }
    }
}

#[test]
fn clipped_weapon_grants_use_the_same_racial_cap() {
    // Stress just this stationary control with a synthetic slow pair.
    // 18 + 9 rage on hit can cross both caps before the 80-rage spend.
    let slow = Weapon {
        min: 1028.6,
        max: 1028.6,
        speed: 10.286,
        dps: 100.,
    };
    let f = Fury::new(&[(112277, 1)]).unwrap();
    let control = |race| f.rampage_sustain(race, &[], false, [&slow; 2]).unwrap();
    let gnome = control("gnome");
    let goblin = control("goblin");
    assert!(gnome.wasted_per_second < goblin.wasted_per_second);
    assert!(gnome.uses_per_second > goblin.uses_per_second);
    for value in [gnome, goblin] {
        assert!(
            (value.generated_per_second - value.spent_per_second - value.wasted_per_second).abs()
                < 1e-9
        );
    }
}
