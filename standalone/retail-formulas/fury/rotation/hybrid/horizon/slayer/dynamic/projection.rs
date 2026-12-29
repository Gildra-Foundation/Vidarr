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

fn maghar(thane: bool, b: &Fury, first: usize, next: usize) -> Vec<Horizon> {
    let mut gear = ItemStats {
        ratings: [15.; 4],
        ..Default::default()
    };
    gear.ratings[first] = 555.;
    gear.ratings[next] = 444.;
    let with = |r: usize| {
        let mut item = gear;
        item.strength += 3.;
        item.ratings[r] += 224.;
        [item]
    };
    let a = with(first);
    let z = with(next);
    let items = [gear];
    let c = candidate(b);
    let orc = Candidate {
        race: "maghar_orc",
        items: &items,
        ..c
    };
    compile(
        thane,
        &[
            Candidate { items: &a, ..c },
            orc,
            Candidate { items: &z, ..c },
            orc,
        ],
        2,
    )
}

#[test]
fn one_joint_rating_for_all_consumers_and_one_refined_ticket() {
    for thane in [true, false] {
        let b = build(thane, 90);
        for (first, next) in [(0, 1), (1, 2), (2, 3), (3, 0)] {
            let models = maghar(thane, &b, first, next);
            let views = models
                .iter()
                .map(|h| {
                    h.variable
                        .as_ref()
                        .unwrap()
                        .view(h, Health::new(220_000_000).unwrap())
                        .unwrap()
                })
                .collect::<Vec<_>>();
            let v = &views[1];
            let x = Point {
                hands: [4 * SEC, 5 * SEC],
                ..Default::default()
            };
            // No contact before the end of the foreground action. The
            // reference has the same stat and no activation on its clock.
            let mut mass = [0.; 2];
            let mut damage = [0.; 2];
            v.row(x, &mut None, |y, p, r| {
                let k = usize::from(y.racial.second);
                let reference = &views[2 * k];
                mass[k] += p;
                damage[k] += p * r.damage;
                assert_eq!(r.racial_casts, 1.);
                close(
                    v.law.speed(&y).attack_haste,
                    reference.law.speed(&y).attack_haste,
                );
                close(
                    v.model(&y).rampage.damage[0],
                    reference.model(&y).rampage.damage[0],
                );
                for hand in 0..3 {
                    close(
                        v.law.white(&y, hand).damage,
                        reference.law.white(&y, hand).damage,
                    );
                }
                if !thane {
                    close(
                        v.terms(&y)?.strike[0].damage,
                        reference.terms(&y)?.strike[0].damage,
                    );
                }
                let mut z = y;
                let left = z.racial.live(v.law.racial);
                z.racial.advance(left - 1);
                assert_eq!(z.racial.second, y.racial.second);
                z.racial.advance(1);
                assert!(!z.racial.second);
                assert!(v.law.active_power(&z).is_none());
                Ok(())
            })
            .unwrap();
            for k in 0..2 {
                close(mass[k], 0.5);
                let mut expected = 0.;
                views[2 * k]
                    .row(x, &mut None, |_, p, r| {
                        expected += p * r.damage;
                        Ok(())
                    })
                    .unwrap();
                close(2. * damage[k], expected);
            }
            for i in 0..64 {
                let u = (i as f64 + 0.5) / 64.;
                let k = usize::from(i >= 32);
                let mut residual = Some(Ticket(2. * u - k as f64));
                let mut control = None;
                views[2 * k]
                    .row(x, &mut residual, |y, p, r| {
                        assert_eq!(p, 1.);
                        control = Some((y, r));
                        Ok(())
                    })
                    .unwrap();
                let (reference, expected) = control.unwrap();
                let mut draw = Some(Ticket(u));
                v.row(x, &mut draw, |y, p, r| {
                    assert_eq!(p, 1.);
                    assert_eq!(y.racial.second, k == 1);
                    assert_eq!(y.elapsed, reference.elapsed);
                    close(r.damage, expected.damage);
                    assert_eq!(y.s.rage, reference.s.rage);
                    let mut next = Some(Ticket(1. - u));
                    v.row(y, &mut next, |z, _, other| {
                        assert_eq!(other.racial_casts, 0.);
                        assert_eq!(z.racial.second, y.racial.second);
                        Ok(())
                    })
                })
                .unwrap();
                assert_eq!(draw.unwrap().0, residual.unwrap().0);
            }
        }
    }
}

#[test]
fn starts_only_at_cast_and_resamples_after_cooldown() {
    let b = build(false, 90);
    let models = maghar(false, &b, 0, 1);
    let h = &models[1];
    let law = h.variable.as_ref().unwrap();
    let v = law.view(h, Health::new(220_000_000).unwrap()).unwrap();
    let mut x = Point {
        hands: [4 * SEC, 5 * SEC],
        queued: Some(Action::Bloodthirst),
        ..Default::default()
    };
    x.s.bt = SEC;
    let mut draw = Some(Ticket(0.75));
    v.row(x, &mut draw, |y, _, r| {
        assert_eq!(r.racial_casts, 0.);
        assert!(!y.racial.second);
        Ok(())
    })
    .unwrap();
    assert_eq!(draw.unwrap().0, 0.75);
    x.queued = Some(Action::Recklessness);
    x.cooldown = 0;
    for u in [0.75, 0.25] {
        let mut successor = None;
        v.row(x, &mut Some(Ticket(u)), |y, p, r| {
            assert_eq!(p, 1.);
            assert_eq!(r.racial_casts, 1.);
            assert_eq!(y.racial.second, u > 0.5);
            successor = Some(y);
            Ok(())
        })
        .unwrap();
        x = successor.unwrap();
        x.racial.advance(120 * SEC);
        x.queued = None;
        x.hands = [4 * SEC, 5 * SEC];
    }
    let solve = |threads| {
        Horizon::compare(&models, 144_000_000, 69002, 16, threads)
            .unwrap()
            .0
    };
    let results = solve(1);
    assert_eq!(results, solve(4));
    assert_eq!(results[1], results[3]);
    close(results[1].racial_casts, 2.);
    close(results[1].racial_seconds, 30.);
}
