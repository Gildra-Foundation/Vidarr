//! Joint checks at the boundaries of manual cooldowns, delayed grants,
//! threshold decisions and the two-bolt support.
use super::super::{tests::thane, *};
use super::MS;

fn close(a: f64, b: f64) {
    assert!((a - b).abs() < 1e-10 * b.abs().max(1.), "{a} vs {b}");
}

fn frame(h: &Horizon, us: u64) -> View<'_> {
    h.variable
        .as_ref()
        .unwrap()
        .view(h, Health::new(us).unwrap())
        .unwrap()
}

fn input(a: Action) -> Point {
    Point {
        queued: Some(a),
        hands: [2000 * MS; 2],
        cooldown: 50000 * MS,
        ..Default::default()
    }
}

#[test]
fn manual_pair_grants_up_to_the_cap_and_only_avatar_resets_clap() {
    for manual in [false, true] {
        let mut extra = vec![
            112205, 112281, 119139, 118833, 134032, 137004, 137003, 137002,
        ];
        if manual {
            extra.push(112285);
        }
        let mut h = thane(&extra);
        h.set_variable_timing(SlayerTiming::M70).unwrap();
        let v = frame(&h, 120_000_000);
        let mut x = Point::default();
        x.s.storm.0 = 3000 * MS as u32;
        x.s.enrage = 3_000_000;
        x.thunder.clap = 1900 * MS;
        let mut r = Reward::default();
        let (action, _) = v.decide(&mut x, &mut r).unwrap();
        assert_eq!(action, Some(Action::Bloodbath));
        assert_eq!(x.s.blast.count, if manual { 2 } else { 1 });
        assert_eq!(x.thunder.blast_left, 15000 * MS as u32);
        assert_eq!(x.thunder.clap, if manual { 0 } else { 1900 * MS });
        assert_eq!(x.s.storm.0, if manual { 23000 } else { 3000 } * MS as u32);
        assert_eq!(r.casts, 1.);
        assert_eq!(r.avatars, f64::from(manual));
        assert_eq!(x.s.rage.points(), 50.);
        assert_eq!(x.auras.berserk(), 0);
        assert_eq!(x.reck, 18000 * MS);
        assert_eq!(v.model(&x).blast.as_ref().unwrap()[0].chance, 0.);
    }
}

#[test]
fn double_bolts_share_the_old_avatar_and_only_one_power_refresh() {
    let h = thane(&[112205, 117382, 117394, 136068, 136070, 118834]);
    let v = frame(&h, 100_000);
    for active in [false, true] {
        let mut x = input(Action::ThunderBlast);
        if active {
            x.s.storm.0 = 500 * MS as u32;
        }
        v.law.thunder.grant(&mut x, 2);
        let m = v.model(&x);
        let spell = m.blast.as_ref().unwrap()[0];
        let b = spell.lightning;
        assert!(spell.forced_lightning && b.rage.points() > 0.);
        let mut mass = [[[0.; 2]; 3]; 2];
        v.row(x, &mut None, |y, p, r| {
            let bolts =
                ((y.s.rage.points() - spell.rage.points()) / b.rage.points()).round() as usize;
            assert!((1..=2).contains(&bolts));
            let avatar = if active {
                // Both bolts see the old buff. Only one +2s extension.
                assert_eq!(y.s.storm.0, 2400 * MS as u32);
                0
            } else {
                let n = if y.s.storm.0 == 0 {
                    0
                } else {
                    (y.s.storm.0 + 100 * MS as u32) / (4000 * MS as u32)
                };
                assert_eq!(
                    y.s.storm.0,
                    (n * 4000 * MS as u32).saturating_sub(100 * MS as u32)
                );
                n as usize
            };
            let power = usize::from(y.s.power.count > 0);
            assert_eq!(y.s.power.count, 2 * power as u8);
            assert_eq!(y.s.blast.count, 1);
            let mut cd = v
                .law
                .timing
                .cooldown(spell.base_cooldown_ms, v.law.speed(&x));
            if avatar > 0 {
                cd = cd.div_ceil(2);
            }
            assert_eq!(y.thunder.clap, cd - 100 * MS);
            close(r.blast, spell.damage);
            close(r.lightning, (1. + b.chance) * b.damage);
            close(r.damage, r.blast + r.lightning);
            assert_eq!(r.blasts, 1.);
            mass[bolts - 1][avatar][power] += p;
            Ok(())
        })
        .unwrap();
        let (p, a, c) = (b.chance, b.avatar_chance, b.burst_chance);
        for (i, rows) in mass.into_iter().enumerate() {
            let (bolt, grants, miss) = if i == 0 {
                (1. - p, [1. - a, a, 0.], 1. - c)
            } else {
                (
                    p,
                    [(1. - a).powi(2), 2. * a * (1. - a), a * a],
                    (1. - c).powi(2),
                )
            };
            for ([q0, q1], g) in rows.into_iter().zip(grants) {
                close(q0, bolt * g * miss);
                close(q1, bolt * g * (1. - miss));
            }
        }
    }
}

#[test]
fn clap_cost_reduces_both_manual_cooldowns_before_the_bolt_grant() {
    for crashing in [false, true] {
        let mut extra = vec![112205, 112281, 112285, 134032, 137472];
        if crashing {
            extra.push(117413);
        }
        let h = thane(&extra);
        let v = frame(&h, 100_000);
        let mut x = input(Action::ThunderClap);
        x.s.rage = Rage::from_points(20.).unwrap();
        x.thunder.avatar_cd = x.cooldown;
        let m = v.model(&x);
        let c = m.clap.unwrap()[0];
        let save = v
            .phases(&x)
            .cast()
            .unwrap()
            .anger
            .unwrap()
            .reduction_us(c.cost)
            .unwrap()
            * 3;
        assert_eq!(c.cost.points(), if crashing { 0. } else { 20. });
        assert_eq!(save == 0, crashing);
        let mut mass = 0.;
        v.row(x, &mut None, |y, p, r| {
            assert_eq!(y.cooldown, x.cooldown - save - 100 * MS);
            assert_eq!(y.thunder.avatar_cd, y.cooldown);
            close(r.clap, c.damage * m.physical);
            close(r.damage, r.clap + r.lightning);
            close(r.rend_applications, f64::from(crashing));
            mass += p;
            Ok(())
        })
        .unwrap();
        close(mass, 1.);
    }
}

#[test]
fn blood_crit_and_blast_grant_are_distinct_even_with_power() {
    let h = thane(&[112205, 117382, 112271, 112281, 119139]);
    let v = frame(&h, 100_000);
    for a in [Action::Bloodthirst, Action::Bloodbath] {
        let mut x = input(a);
        if a == Action::Bloodbath {
            x.reck = 5000 * MS;
        }
        x.s.power.count = 2;
        x.power_left = 3000 * MS as u32;
        let mut both = 0.;
        let mut grant = 0.;
        v.row(x, &mut None, |y, p, r| {
            assert_eq!(y.s.bt, 0);
            assert_eq!(y.s.power.count, 1);
            if y.s.blast.count == 1 {
                grant += p;
                both += p * r.gushing_applications;
                assert_eq!(y.thunder.blast_left, 14900 * MS as u32);
            }
            Ok(())
        })
        .unwrap();
        close(grant, 0.35);
        close(both, 0.35 * v.model(&x).strikes.bt_crit);
    }
}

#[test]
fn queue_cancels_an_expired_replacement_instead_of_casting_clap() {
    let mut h = thane(&[112205, 117382, 117413]);
    h.set_variable_timing(SlayerTiming::M70_FIXED).unwrap();
    let v = frame(&h, 2_000_000);
    let mut x = Point {
        hands: [1000 * MS; 2],
        ..Default::default()
    };
    x.s.blast.count = 1;
    x.thunder.blast_left = 100 * MS as u32;
    x.thunder.clap = 120 * MS;
    let mut mass = 0.;
    v.row(x, &mut None, |mut y, p, r| {
        assert_eq!(r.damage, 0.);
        assert_eq!(y.queued, Some(Action::ThunderBlast));
        assert_eq!(y.s.blast.count, 0);
        assert_eq!(y.elapsed, 120 * MS);
        assert_eq!(v.decide(&mut y, &mut Reward::default())?, (None, 100 * MS));
        assert_eq!(y.queued, None);
        mass += p;
        Ok(())
    })
    .unwrap();
    close(mass, 1.);
}

#[test]
fn activation_sources_and_flashing_keep_distinct_tables() {
    use super::super::super::tests::candidate;
    use crate::fury::Fury;
    let builds = [
        vec![],
        vec![112285],
        vec![117402],
        vec![117402, 112285],
        vec![117402, 112285, 117394],
    ]
    .map(|extra| {
        let entries = [
            112261, 112265, 112277, 117400, 112205, 112281, 117382, 137472, 117413, 112271, 136070,
            136068, 112301,
        ]
        .into_iter()
        .chain(extra)
        .map(|id| (id, 1))
        .collect::<Vec<_>>();
        Fury::new(&entries).unwrap()
    });
    let inputs = builds.each_ref().map(candidate);
    let mut models = Horizon::prepare_thane_variable_charge(&inputs, 3).unwrap();
    for h in &mut models {
        h.set_variable_timing(SlayerTiming::M70).unwrap();
    }
    let (a, _) = Horizon::compare(&models, 40_000_000, 531, 128, 4).unwrap();
    for (i, f) in a.iter().enumerate() {
        let own = Horizon::compare(&models[i..=i], 40_000_000, 531, 128, 1)
            .unwrap()
            .0;
        assert_eq!(*f, own[0]);
        assert_eq!(f.avatar_casts, f64::from(matches!(i, 1 | 3 | 4)));
        assert_eq!(f.avatar_seconds > 0., i != 0);
        assert!(f.clap_dps > 0. && f.blast_dps > 0. && f.rend_dps > 0. && f.gushing_dps > 0.);
        close(f.rend_applications, f.clap_casts + f.blast_casts);
    }
    assert!(a[4].lightning_dps > a[3].lightning_dps);
}

#[cfg(feature = "slayer-audit")]
#[test]
fn charge_reck_and_thunder_conserve_rage_in_both_solvers() {
    use super::super::super::tests::candidate;
    use crate::fury::{rotation::hybrid::Pull, Fury};
    let builds = [false, true].map(|free| {
        let entries = [
            112261, 112265, 112277, 117400, 112205, 112281, 119139, 117382, 117402, 112285, 117394,
            118834, 117404, 112271, 112301,
        ]
        .into_iter()
        .chain(free.then_some(117413))
        .map(|id| (id, 1))
        .collect::<Vec<_>>();
        Fury::new(&entries).unwrap()
    });
    let inputs = builds.each_ref().map(candidate);
    let pull = Pull {
        charge: true,
        off_hand_us: 50_000,
    };
    let mut models = Horizon::prepare_thane_variable_pull(&inputs, pull, 2).unwrap();
    for h in &mut models {
        h.set_variable_timing(SlayerTiming::M70).unwrap();
    }
    let (forecasts, _) = Horizon::compare(&models, 120_000_000, 5401, 64, 2).unwrap();
    for (i, h) in models.iter().enumerate() {
        let long = forecasts[i];
        assert!(long.clap_casts > 0. && long.blast_casts > 0.);
        assert!(long.slayer_audit.blood_casts > 0. && long.slayer_audit.blow_casts > 0.);
        assert!(long.slayer_audit.execute_spent > 0.);
        assert!(long.slayer_audit.wasted_rage > 0.);
        let cost = frame(h, 120_000_000).model(&Point::default()).cost.points();
        for f in [h.exact(3_000_000, 50_000).unwrap(), long] {
            let a = f.slayer_audit;
            assert!(a.charge > 0. && f.reck_casts > 0. && f.avatar_casts > 0.);
            close(a.raw_rage - a.wasted_rage, a.rage);
            close(a.rampage_spent, f.rampage_casts * cost);
            close(
                a.thunder_spent,
                f.clap_casts * if i == 0 { 20. } else { 0. },
            );
            close(
                a.rage,
                a.rampage_spent + a.thunder_spent + a.execute_spent + a.final_rage,
            );
        }
    }
}

#[test]
fn natural_pulls_keep_both_clocks_equal_and_snap_saturates_before_the_next_choice() {
    use super::super::super::tests::candidate;
    use crate::fury::{rotation::hybrid::Pull, Fury};

    // Both clocks start ready. Recklessness has priority in the queue, both
    // activations are instant, and time and Anger Management subtract the
    // same amount. A background Avatar only extends the aura. Thus the two
    // charges from manual Avatar fill the cap before Snap can change a choice.
    fn edges(v: &View<'_>, x: Point, draw: Option<f64>) -> Vec<(Point, f64, f64, f64, f64)> {
        let mut out = Vec::new();
        v.row(x, &mut draw.map(Ticket), |y, p, r| {
            assert!(y.elapsed > x.elapsed);
            assert_eq!(y.cooldown, y.thunder.avatar_cd);
            assert_ne!(y.queued, Some(Action::Avatar));
            assert_eq!(r.casts, r.avatars);
            out.push((y, p, r.casts, r.blasts, r.damage));
            Ok(())
        })
        .unwrap();
        close(out.iter().map(|e| e.1).sum(), 1.);
        out
    }

    let pull = Pull {
        charge: true,
        off_hand_us: 50_000,
    };
    for (abandon, anger) in [(false, false), (true, false), (false, true), (true, true)] {
        // Compile independently so a shared representative cannot mask a difference.
        let [plain, snap] = [false, true].map(|with_snap| {
            let entries = [
                112261, 112265, 112277, 117400, 117402, 117404, 112205, 112281, 112285, 117382,
                136068, 136070, 112224,
            ]
            .into_iter()
            .chain(abandon.then_some(119139))
            .chain(anger.then_some(134032))
            .chain(with_snap.then_some(118833))
            .map(|id| (id, 1))
            .collect::<Vec<_>>();
            let build = Fury::new(&entries).unwrap();
            let mut h = Horizon::prepare_thane_variable_pull(&[candidate(&build)], pull, 1)
                .unwrap()
                .pop()
                .unwrap();
            h.set_variable_timing(SlayerTiming::M70).unwrap();
            h
        });
        assert_eq!(
            plain.exact(3_000_000, 50_000).unwrap(),
            snap.exact(3_000_000, 50_000).unwrap()
        );
        let [a, b] = [&plain, &snap].map(|h| frame(h, 210_000_000));
        let mut x = Point::default();
        let mut rng = Stream::new(55031, 0);
        a.open(
            pull.off_hand_us,
            &mut Some(Ticket(rng.uniform())),
            &mut Reward::default(),
            |y, _| x = y,
        )
        .unwrap();
        assert_eq!((x.cooldown, x.thunder.avatar_cd), (0, 0));
        let mut casts = Vec::new();
        while x.elapsed < a.hp.length() {
            // Check every conditional successor of each visited state, then
            // follow one common sample to reach the next natural recast.
            assert!(edges(&a, x, None) == edges(&b, x, None));
            let draw = Some(rng.uniform());
            let row = edges(&a, x, draw);
            assert!(row == edges(&b, x, draw));
            assert_eq!(row.len(), 1);
            if row[0].2 == 1. {
                casts.push(x.elapsed);
            }
            x = row[0].0;
        }
        assert!(casts.len() >= 3);
        assert_eq!(casts[0], 0);
        assert_eq!(casts[1] < 90_000 * MS, anger);
    }
}

#[test]
fn snap_can_be_spent_before_avatar_only_outside_the_queue_window() {
    let mut h = thane(&[112205, 112281, 119139, 112285, 118833]);
    h.set_variable_timing(SlayerTiming::M70).unwrap();
    let v = frame(&h, 30_000_000);
    // Stress a pre-existing offset. On an unmodified pull the cooldowns
    // are equal, and Anger Management subtracts the same amount from both.
    for offset in [0, 1, 249, 250, 251] {
        let mut x = Point {
            hands: [4000 * MS; 2],
            ..Default::default()
        };
        x.s.bt = 3000 * MS;
        x.s.enrage = 4_000_000;
        x.thunder.avatar_cd = offset * MS;
        let mut mass = 0.;
        v.row(x, &mut None, |mut y, p, r| {
            assert_eq!(r.casts, 1.);
            assert_eq!(y.cooldown + y.elapsed, 90_000 * MS);
            match offset {
                0 => {
                    // Two available charges before the attack and one left.
                    assert_eq!((r.avatars, r.blasts), (1., 1.));
                    assert_eq!(y.s.blast.count, 1);
                }
                1..=250 => {
                    assert_eq!(y.elapsed, offset * MS);
                    assert_eq!((r.avatars, r.blasts), (0., 0.));
                    assert_eq!(y.queued, Some(Action::Avatar));
                    assert_eq!(y.s.blast.count, 1);
                }
                _ => {
                    assert_eq!((r.avatars, r.blasts), (0., 1.));
                    assert_eq!(y.s.blast.count, 0);
                    assert!(y.thunder.clap > 0 && y.elapsed > offset * MS);
                }
            }
            if offset > 0 {
                let mut next = Reward::default();
                v.decide(&mut y, &mut next)?;
                assert_eq!((next.casts, next.avatars), (0., 1.));
                assert_eq!(y.s.blast.count, 2);
                assert_eq!(y.thunder.clap, 0);
            }
            mass += p;
            Ok(())
        })
        .unwrap();
        close(mass, 1.);
    }
}

#[test]
fn snap_shares_only_inert_or_saturated_grants_in_both_input_orders() {
    use super::super::super::tests::candidate;
    use crate::fury::Fury;
    use std::sync::Arc;

    // Sharing a saturated Snap with an empty choice never permits taking
    // Flashing Skies on the same node.
    assert!(matches!(
        Fury::new(&[(117394, 1), (118833, 1)]),
        Err(Error::Choice)
    ));
    for (extra, share) in [
        (&[][..], true), // No Recklessness to trigger Snap.
        (&[112285, 117402], true),
        (&[112281, 112285, 117402], true),
        (
            &[112281, 112285, 117402, 119139, 134032, 117382, 112224],
            true,
        ),
        (&[112281, 112285], false), // Avatar grants no charges.
        (&[112281, 117402], false), // Background Avatar does not grant charges.
    ] {
        let builds = [false, true].map(|snap| {
            let entries = [112261, 112265, 112277, 117400, 112205]
                .into_iter()
                .chain(extra.iter().copied())
                .chain(snap.then_some(118833))
                .map(|id| (id, 1))
                .collect::<Vec<_>>();
            Fury::new(&entries).unwrap()
        });
        let mut inputs = builds.each_ref().map(candidate);
        for _ in 0..2 {
            let mut pair = Horizon::prepare_thane_variable_charge(&inputs, 2).unwrap();
            for (left, right) in pair[0].phases.iter().zip(&pair[1].phases) {
                assert_eq!(Arc::ptr_eq(left, right), share);
                assert_eq!(left.key == right.key, share);
            }
            assert_eq!(pair[0].share(&pair[1]).is_some(), share);
            pair[0].set_variable_timing(SlayerTiming::M70).unwrap();
            assert!(pair[0].share(&pair[1]).is_none());
            pair[1].set_variable_timing(SlayerTiming::M70).unwrap();
            let (rows, _) = Horizon::compare(&pair, 120_000_000, 56107, 32, 2).unwrap();
            assert_eq!(rows[0] == rows[1], share);
            for (input, row) in inputs.iter().zip(rows) {
                let mut single =
                    Horizon::prepare_thane_variable_charge(std::slice::from_ref(input), 1).unwrap();
                single[0].set_variable_timing(SlayerTiming::M70).unwrap();
                let (own, _) = Horizon::compare(&single, 120_000_000, 56107, 32, 1).unwrap();
                assert_eq!(row, own[0]);
            }
            inputs.reverse();
        }
    }
}

#[test]
fn unused_blast_drivers_share_preparation_only_when_clap_is_absent() {
    use super::super::super::tests::candidate;
    use crate::fury::Fury;
    use std::sync::Arc;
    for clap in [false, true] {
        let builds = [0, 117382, 118833].map(|extra| {
            let entries = [
                112261, 112265, 112277, 117400, 117402, 112281, 119139, extra,
            ]
            .into_iter()
            .chain(clap.then_some(112205))
            .filter(|&id| id != 0)
            .map(|id| (id, 1))
            .collect::<Vec<_>>();
            Fury::new(&entries).unwrap()
        });
        let inputs = builds.each_ref().map(candidate);
        // Every variant must also work as the table representative.
        for start in 0..3 {
            let mut list = inputs;
            list.rotate_left(start);
            let models = Horizon::prepare_thane_variable_charge(&list, 2).unwrap();
            for m in &models[1..] {
                assert_eq!(Arc::ptr_eq(&models[0].phases[0], &m.phases[0]), !clap);
            }
            let (rows, _) = Horizon::compare(&models, 30_000_000, 5441, 32, 2).unwrap();
            for (row, input) in rows.iter().zip(list) {
                let single = Horizon::prepare_thane_variable_charge(&[input], 1).unwrap();
                let (own, _) = Horizon::compare(&single, 30_000_000, 5441, 32, 1).unwrap();
                assert_eq!(*row, own[0]);
                assert_eq!(
                    row.blast_casts > 0.,
                    clap && (input.build.entry(117382).is_some()
                        || input.build.entry(118833).is_some())
                );
            }
        }
    }
}
