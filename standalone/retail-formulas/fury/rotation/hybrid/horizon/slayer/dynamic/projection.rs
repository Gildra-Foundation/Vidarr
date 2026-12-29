//! Compare the entire projected family against a passive build with
//! equivalent gear, including effects on the secondary hand.
use super::super::tests::candidate;
use super::*;
use crate::fury::{equipped::ItemStats, rotation::hybrid::Pull, Fury};

const SEC: u64 = 3_000_000;
fn close(a: f64, b: f64) {
    assert!((a - b).abs() <= 1e-9 * b.abs().max(1.), "{a} vs {b}");
}
fn build(thane: bool, level: u8) -> Fury {
    let ids: &[_] = if thane {
        &[
            112261, 112265, 112277, 117400, 117402, 117404, 112281, 137004,
        ]
    } else {
        &[112261, 112265, 112277, 117411, 112281, 137004]
    };
    Fury::at_level(&ids.iter().map(|&id| (id, 1)).collect::<Vec<_>>(), level).unwrap()
}
fn compile(thane: bool, cases: &[Candidate<'_>], workers: usize) -> Vec<Horizon> {
    let pull = Pull {
        charge: true,
        off_hand_us: 800000,
    };
    if thane {
        Horizon::prepare_thane_variable_pull(cases, pull, workers)
    } else {
        Horizon::prepare_slayer_variable_pull(cases, pull, workers)
    }
    .unwrap()
}

#[test]
fn fireblood_preserves_opening_and_projects_every_berserk_stack() {
    for thane in [true, false] {
        for (level, bonus) in [(81, 78.), (90, 252.)] {
            let b = build(thane, level);
            let equip = |strength| {
                [ItemStats {
                    strength,
                    ..Default::default()
                }]
            };
            let plain = equip(2.);
            let active = equip(2. + bonus);
            let c = Candidate {
                full_plate: true,
                ..candidate(&b)
            };
            let fire = Candidate {
                race: "dark_iron_dwarf",
                ..c
            };
            let cases = [
                Candidate { items: &plain, ..c },
                fire,
                Candidate {
                    items: &active,
                    ..c
                },
                fire,
            ];
            let models = compile(thane, &cases, 2);
            let [base, dwarf, extra, other] = &models[..] else {
                unreachable!()
            };
            assert_eq!(base.opening, dwarf.opening);
            assert!(dwarf.opening < extra.opening);
            assert_eq!(dwarf.share(other), Some(1.));
            assert_eq!(dwarf.share(base), None);
            let a = dwarf.exact(2_100_000, 150000).unwrap();
            let e = extra.exact(2_100_000, 150000).unwrap();
            close(a.racial_casts, 1.);
            close(a.racial_seconds, 2.1);
            close(a.dps * 2.1 - dwarf.opening, e.dps * 2.1 - extra.opening);
            let law = dwarf.variable.as_ref().unwrap();
            let hp = Health::new(220_000_000).unwrap();
            let v = law.view(dwarf, hp).unwrap();
            let mut x = Point::default();
            let mut r = Reward::default();
            v.racial(&mut x, &mut r, 0).unwrap();
            for dt in [0, 8 * SEC - 1, 8 * SEC, 120 * SEC - 1] {
                let mut y = x;
                y.racial.advance(dt);
                let reference = if dt < 8 * SEC { extra } else { base };
                let control = reference.variable.as_ref().unwrap();
                for (left, right) in law
                    .damage(&y)
                    .snapshots
                    .iter()
                    .zip(&control.damage.snapshots)
                {
                    for (l, r) in left.iter().zip(right) {
                        close(l.rampage.damage[0], r.rampage.damage[0]);
                    }
                }
            }
            let a = Horizon::compare(&models, 7_900_000, 69001, 16, 2)
                .unwrap()
                .0;
            assert_eq!(a[1], a[3]);
            close(
                a[1].dps * 7.9 - dwarf.opening,
                a[2].dps * 7.9 - extra.opening,
            );
        }
    }
}
