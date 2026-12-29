//! Independent properties of the racial priority, before confirmation.

use super::*;
use crate::{
    armor::Armor,
    fury::rotation::{hybrid::Candidate, Grid},
};

const MAIN: Weapon = Weapon {
    min: 300.,
    max: 400.,
    speed: 3.5,
    dps: 100.,
};
const OFF: Weapon = Weapon {
    min: 152.,
    max: 208.,
    speed: 2.4,
    dps: 75.,
};
const HANDS: [&Weapon; 2] = [&MAIN, &OFF];

fn build(level: u8, extra: &[u32]) -> Fury {
    let mut ids = vec![
        (112261, 1),
        (112265, 1),
        (112277, 1),
        (112292, 2),
        (112272, 1),
        (112267, 1),
        (112216, 1),
    ];
    ids.extend(extra.iter().map(|&id| (id, 1)));
    Fury::at_level(&ids, level).unwrap()
}

fn close(a: f64, b: f64) {
    assert!((a - b).abs() <= 2e-12 * b.abs().max(1.), "{a} vs {b}");
}

fn gear(seed: &mut u32) -> ItemStats {
    let mut draw = |n| {
        *seed = seed.wrapping_mul(1664525).wrapping_add(1013904223);
        f64::from((*seed >> 8) % n)
    };
    ItemStats {
        strength: draw(4000u32) / 2.,
        ratings: [draw(750), draw(80) * 10., draw(800), draw(400)],
        ..Default::default()
    }
}

fn scores(f: &Fury, race: &str, item: ItemStats) -> [f64; 2] {
    [
        f.static_priority(race, &[item], false, HANDS).unwrap(),
        f.enrage_priority(race, &[item], false, HANDS).unwrap(),
    ]
}

#[test]
fn flat_ap_matches_two_independent_strength_controls() {
    // At 1 AP per strength, no plate and no strength multiplier, two
    // Pandaren controls reproduce the entire Orc loadout independently.
    let mut seed = 0x686801;
    for (level, bonus) in [(81, 52.), (90, 168.)] {
        for extra in [&[][..], &[134033, 112281, 117400, 118834]] {
            let f = build(level, extra);
            for _ in 0..64 {
                let item = gear(&mut seed);
                let mut other = item;
                other.strength += 3.;
                let base = scores(&f, "pandaren", other);
                other.strength += bonus;
                let active = scores(&f, "pandaren", other);
                let result = scores(&f, "orc", item);
                for i in 0..2 {
                    assert!(active[i] > result[i] && result[i] > base[i]);
                    close(result[i], (105. * base[i] + 15. * active[i]) / 120.);
                }
            }
        }
    }
}

#[test]
fn berserking_uses_recklessness_and_rebuilds_the_timer_law() {
    // At level 90, 44 haste rating gives one point below 30%. Use
    // 10*k -> 440+11*k to obtain two ordinary, exact integer controls.
    // Use 3.5 s for the main hand here. A 3.6 s weapon hits a rounding
    // boundary where the integer control is no longer equivalent (below).
    let mut seed = 0x686802;
    let with = build(90, &[112281, 137004]);
    let without = build(90, &[137004]);
    for _ in 0..128 {
        let item = gear(&mut seed);
        let mut other = item;
        other.strength += 1.;
        let base = scores(&with, "pandaren", other);
        assert_eq!(
            scores(&without, "troll", item),
            scores(&without, "pandaren", other)
        );
        other.ratings[1] = 440. + 11. * (item.ratings[1] / 10.);
        let active = scores(&with, "pandaren", other);
        let result = scores(&with, "troll", item);
        for i in 0..2 {
            close(result[i], 0.9 * base[i] + 0.1 * active[i]);
        }
    }
}

#[test]
fn the_half_millisecond_boundary_uses_sequential_division() {
    // M70 player.cpp:4990–5009 divides the base interval by the racial.
    // 720 and 1232 yield the same real-valued speed, but only the latter
    // produces 2812.5 ms exactly, so the two weapon clocks must differ.
    let f = build(90, &[112281]);
    let item = |h| ItemStats {
        ratings: [0., h, 0., 0.],
        ..Default::default()
    };
    let main = Weapon {
        max: 420.,
        speed: 3.6,
        ..MAIN
    };
    let hands = [&main, &OFF];
    let mut windows = Vec::new();
    f.window_priority("troll", &[item(720.)], true, hands, |s, _, _, _| {
        let w = f.auto_attacks("troll", s, hands, Active::default())?;
        windows.push(w.main.interval_seconds);
        Ok(1.)
    })
    .unwrap();
    let control = f.precombat("pandaren", &[item(1232.)], true).unwrap();
    let ordinary = f
        .auto_attacks("pandaren", &control, hands, Active::default())
        .unwrap();
    assert_eq!(windows.len(), 2);
    close(windows[1], 2.812);
    close(ordinary.main.interval_seconds, 2.813);
}

#[test]
fn blood_fury_follows_stack_strength_and_precedes_the_ap_multiplier() {
    let mut seed = 0x686803;
    for (level, bonus) in [(81, 52.), (90, 168.)] {
        let f = build(level, &[137004, 134033]);
        for _ in 0..64 {
            let items = [gear(&mut seed)];
            let unbuffed = f.precombat("orc", &items, true).unwrap();
            let stacked = f.precombat_with_berserk("orc", &items, true, 1).unwrap().0;
            let mut plain = [0.; 4];
            let mut calls = 0;
            f.window_priority("orc", &items, true, HANDS, |stats, _, rampage, _| {
                calls += 1;
                if calls == 1 {
                    plain = rampage.damage;
                } else {
                    close(stats.strength, unbuffed.strength + bonus);
                    for i in 0..4 {
                        let weapon = HANDS[usize::from(i % 2 == 0)].dps * 6.;
                        let strength = if i == 0 {
                            unbuffed.strength
                        } else {
                            stacked.strength
                        };
                        let ap = |extra: f64| ((strength + extra) * 1.03 + weapon * 1.03).round();
                        close(rampage.damage[i], plain[i] * ap(bonus) / ap(0.));
                    }
                }
                Ok(1.)
            })
            .unwrap();
            assert_eq!(calls, 2);
        }
    }
}

#[test]
fn a_failed_window_never_becomes_an_unbuffed_score() {
    let f = build(90, &[112281]);
    for race in ["orc", "troll", "dark_iron_dwarf"] {
        let mut calls = 0;
        let result = f.window_priority(race, &[], true, HANDS, |_, _, _, _| {
            calls += 1;
            if calls == 1 {
                Ok(1.)
            } else {
                Err(Error::Overflow.into())
            }
        });
        assert!(matches!(result, Err(Failure::Formula(Error::Overflow))));
    }
    for race in ["troll ", "zandalari_troll", "vulpera"] {
        assert!(f.static_priority(race, &[], true, HANDS).is_err());
        assert!(f.enrage_priority(race, &[], true, HANDS).is_err());
    }
}

#[test]
fn mixed_windows_keep_scalar_values_with_different_worker_counts() {
    let f = build(90, &[112281, 134033, 137004]);
    let mut seed = 0x686804;
    let items = (0..64).map(|_| [gear(&mut seed)]).collect::<Vec<_>>();
    let candidates = items
        .iter()
        .enumerate()
        .map(|(i, row)| Candidate {
            race: ["troll", "orc", "pandaren", "dark_iron_dwarf", "maghar_orc"][i % 5],
            build: &f,
            items: row,
            full_plate: true,
            weapons: if i % 2 == 0 { HANDS } else { [&OFF, &MAIN] },
            target: Armor::RAID_90.into(),
            resolution: Grid::Exact.into(),
        })
        .collect::<Vec<_>>();
    for workers in [1, 4] {
        let fixed = Candidate::static_priorities(&candidates, workers).unwrap();
        let enrage = Candidate::enrage_priorities(&candidates, workers).unwrap();
        for (i, c) in candidates.iter().enumerate() {
            assert_eq!(
                fixed[i],
                f.static_priority(c.race, c.items, true, c.weapons).unwrap()
            );
            assert_eq!(
                enrage[i],
                f.enrage_priority(c.race, c.items, true, c.weapons).unwrap()
            );
        }
    }
}

#[test]
fn fireblood_matches_strength_before_plate_and_berserk() {
    // At either level M70 gives Dark Iron two more points than Pandaren.
    // Switch on plate and the later Rampage stack independently.
    let mut seed = 0x696901;
    for (level, bonus) in [(81, 78.), (90, 252.)] {
        for extra in [&[][..], &[137004, 134033, 117400, 118834]] {
            let f = build(level, extra);
            for k in 0..64 {
                let mut item = gear(&mut seed);
                item.strength += 0.25;
                let compare = |race: &str, gain| {
                    let gear = [ItemStats {
                        strength: item.strength + gain,
                        ..item
                    }];
                    let plate = k % 2 == 0;
                    [
                        f.static_priority(race, &gear, plate, HANDS).unwrap(),
                        f.enrage_priority(race, &gear, plate, HANDS).unwrap(),
                    ]
                };
                let base = compare("pandaren", 2.);
                let active = compare("pandaren", 2. + bonus);
                let actual = compare("dark_iron_dwarf", 0.);
                for i in 0..2 {
                    assert!(active[i] > actual[i] && actual[i] > base[i]);
                    close(actual[i], (112. * base[i] + 8. * active[i]) / 120.);
                }
            }
        }
    }
}

#[test]
fn ancestral_call_matches_two_separate_equipped_ratings() {
    // Force all twelve ordered pairs, also cover an unambiguous tie for
    // first place. Use separate controls to keep rounding, DR, both weapon
    // periods and Deft Experience's crit-dependent extension independent.
    let mut seed = 0x696902;
    for (level, bonus) in [(81, 69.), (90, 224.)] {
        let f = build(level, &[137004, 134033, 117400, 118834]);
        for a in 0..4 {
            for b in (0..4).filter(|&b| b != a) {
                for k in 0..16 {
                    let mut item = gear(&mut seed);
                    let lead = 800. + k as f64 * 70.;
                    item.ratings[b] = lead;
                    item.ratings[a] = lead + (k % 4) as f64;
                    let actual = scores(&f, "maghar_orc", item);
                    item.strength += 3.;
                    let base = scores(&f, "pandaren", item);
                    let [first, second] = [a, b].map(|index| {
                        let mut active = item;
                        active.ratings[index] += bonus;
                        scores(&f, "pandaren", active)
                    });
                    for i in 0..2 {
                        close(actual[i], (14. * base[i] + first[i] + second[i]) / 16.);
                    }
                }
            }
        }
    }
}

#[test]
fn ancestral_call_prices_tied_gear_and_propagates_a_failed_second_outcome() {
    let f = build(90, &[137004]);
    let items = [ItemStats {
        ratings: [445., 226., 275., 275.],
        ..Default::default()
    }];
    let active = scores(&f, "maghar_orc", items[0]);
    let control = |stat: Option<usize>| {
        let mut item = items[0];
        item.strength += 3.;
        if let Some(i) = stat {
            item.ratings[i] += 224.;
        }
        scores(&f, "pandaren", item)
    };
    let [base, crit, mastery] = [None, Some(0), Some(2)].map(control);
    for i in 0..2 {
        close(active[i], (14. * base[i] + crit[i] + mastery[i]) / 16.);
    }
    let mut calls = 0;
    let result = f.window_priority("maghar_orc", &items, true, HANDS, |_, _, _, _| {
        calls += 1;
        if calls < 3 {
            Ok(1.)
        } else {
            Err(Error::Overflow.into())
        }
    });
    assert_eq!(calls, 3);
    assert!(matches!(result, Err(Failure::Formula(Error::Overflow))));
}
