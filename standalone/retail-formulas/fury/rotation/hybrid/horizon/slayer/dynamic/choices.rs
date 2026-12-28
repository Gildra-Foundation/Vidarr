use super::{tests::model, *};

fn close(a: f64, b: f64) {
    assert!((a - b).abs() <= 1e-10 * b.abs().max(1.), "{a} vs {b}");
}

#[test]
fn brutal_grants_only_after_the_final_pair() {
    let h = model(&[112284, 123409]);
    let v = h
        .variable
        .as_ref()
        .unwrap()
        .view(&h, Health::new(1_000_000).unwrap())
        .unwrap();
    assert_eq!(v.slayer.unwrap().brutal.extra, 0.5);
    for (us, expected) in [(1_000_001, 0), (1_000_000, 30_000_000)] {
        let mut x = Point {
            hands: [9_000_000; 2],
            ..Point::default()
        };
        x.spin.remaining = us * 3;
        x.spin.tick = 3_000_000;
        let mut mass = 0.;
        v.row(x, &mut None, |y, p, r| {
            assert_eq!(r.bladestorm_ticks, 1.);
            assert_eq!(y.brutal, expected);
            mass += p;
            Ok(())
        })
        .unwrap();
        close(mass, 1.);
    }
}

#[test]
fn brutal_checks_each_landing_and_the_previous_pair_can_consume_it() {
    let h = model(&[123409]);
    let v = h
        .variable
        .as_ref()
        .unwrap()
        .view(&h, Health::new(900_000).unwrap())
        .unwrap();
    let mut x = Point {
        hands: [5_000_000; 2],
        ..Point::default()
    };
    x.queued = Some(Action::Rampage);
    x.s.rage = v.model(&x).cost;
    x.s.enrage = 4_000_000;
    let m = v.model(&x);
    let [a, b, c, d] = m.rampage.damage.map(|n| n * m.physical);
    for (brutal, tail, expected) in [
        (0, 0, 0.),
        (900_000, 0, a),
        (900_001, 0, a + b),
        (2_700_000, 0, a + b),
        (30_000_000, 0, a + b + c + d),
        (30_000_000, 300_000, a + c + d),
    ] {
        let mut mass = 0.;
        v.row(Point { brutal, tail, ..x }, &mut None, |y, p, r| {
            assert_eq!(r.rampages, 1.);
            assert_eq!(y.brutal, 0);
            close(r.brutal, expected);
            close(r.final_brutal, expected);
            mass += p;
            Ok(())
        })
        .unwrap();
        close(mass, 1.);
    }
}

fn grant_craze(v: &View<'_>, mut x: Point, count: u8, left: u64) -> Point {
    let t = v.model(&x).blood;
    for _ in 0..count {
        x.s.blood = t
            .advance_fixed(x.s.blood, Some(Action::RagingBlow), false, 0, v.h.unit)
            .unwrap();
    }
    x.s.blood = t
        .advance_fixed(x.s.blood, None, false, 60_000_000 - left, v.h.unit)
        .unwrap();
    x
}

#[test]
fn fierce_spends_on_both_lists_and_rearms_only_on_the_same_critical() {
    let h = model(&[117384, 112284, 136074, 112271, 112281, 119139, 112274]);
    let v = h
        .variable
        .as_ref()
        .unwrap()
        .view(&h, Health::new(1_000).unwrap())
        .unwrap();
    for background in [false, true] {
        for bath in [false, true] {
            let mut x = Point {
                hands: [9_000_000; 2],
                cooldown: 12_000_000,
                reck: if bath { 10_000_000 } else { 0 },
                ..Point::default()
            };
            if background {
                x.spin.remaining = 3_000;
                x.spin.tick = 3_000;
                x.spin.odd = true;
            } else {
                x.queued = Some(if bath {
                    Action::Bloodbath
                } else {
                    Action::Bloodthirst
                });
            }
            let run = |fierce, craze_left| {
                let mut mass = [0.; 2];
                let mut damage = 0.;
                v.row(
                    grant_craze(&v, Point { fierce, ..x }, 5, craze_left),
                    &mut None,
                    |y, p, r| {
                        assert_eq!(y.s.blood.craze_count_and_age(), (0, 0));
                        let crit = r.gushing_applications > 0.;
                        if background {
                            assert_eq!(r.unhinged_crits, f64::from(crit));
                            assert_eq!(r.unhinged_bb, f64::from(bath));
                            assert_eq!(r.unhinged_bt, f64::from(!bath));
                        }
                        assert_eq!(
                            y.fierce,
                            if crit {
                                36_000_000 - if background { 0 } else { 3_000 }
                            } else {
                                0
                            }
                        );
                        mass[usize::from(crit)] += p;
                        damage += p * if background {
                            r.unhinged
                        } else {
                            r.damage - r.slayer
                        };
                        Ok(())
                    },
                )
                .unwrap();
                close(mass.iter().sum(), 1.);
                close(mass[1], v.model(&x).strikes.bt_crit);
                assert!(mass[0] > 0. && damage > 0.);
                damage
            };
            let plain = run(0, 0);
            close(run(3_001, 3_001), plain * 1.50);
            close(run(0, 3_000), plain * if background { 1. } else { 1.25 });
            close(run(3_001, 0), plain * 1.2);
            close(run(3_000, 0), plain * if background { 1. } else { 1.2 });
        }
    }
}

#[test]
fn shared_brutal_tracks_the_window_even_when_only_cyclone_requests_rend() {
    let a = model(&[112284, 112281, 117417, 112198, 117407, 117383, 137472]);
    let b = model(&[112284, 112281, 117417, 112198, 117407, 123409]);
    let c = model(&[112284, 112281, 117417, 112198, 117407]);
    assert_eq!(a.share(&b), Some(1.));
    assert_eq!(c.share(&a), Some(1.));
    let mut models = [a, b, c];
    let run = |m: &[Horizon], workers| {
        Horizon::compare(m, 41_000_000, 5101, 128, workers)
            .unwrap()
            .0
    };
    let [cyclone, brutal, plain] = models
        .each_ref()
        .map(|m| run(std::slice::from_ref(m), 1)[0]);
    assert!(brutal.brutal_finish_bonus_dps > 0.);
    assert_eq!(cyclone.brutal_finish_bonus_dps, 0.);
    close(brutal.dps - plain.dps, brutal.brutal_finish_bonus_dps);
    close(
        cyclone.dps - plain.dps,
        cyclone.rend_dps + 0.2 * plain.bladestorm_dps,
    );
    assert_eq!(brutal.bladestorm_dps, plain.bladestorm_dps);
    #[cfg(feature = "slayer-audit")]
    close(
        brutal.slayer_audit.rampage - plain.slayer_audit.rampage,
        brutal.brutal_finish_bonus_dps * 41.,
    );
    assert_eq!(run(&models, 3), [cyclone, brutal, plain]);
    models.reverse();
    assert_eq!(run(&models, 2), [plain, brutal, cyclone]);
}

#[test]
fn bloodcraze_refreshes_one_stack_per_blow_including_at_cap() {
    let h = model(&[112274, 112281, 119139]);
    let v = h
        .variable
        .as_ref()
        .unwrap()
        .view(&h, Health::new(1_000).unwrap())
        .unwrap();
    for replaced in [false, true] {
        for start in [0, 2, 5] {
            let x = Point {
                hands: [5_000_000; 2],
                cooldown: 24_000_000,
                reck: if replaced { 10_000_000 } else { 0 },
                queued: Some(if replaced {
                    Action::CrushingBlow
                } else {
                    Action::RagingBlow
                }),
                ..Point::default()
            };
            let mut mass = 0.;
            v.row(grant_craze(&v, x, start, 1), &mut None, |y, p, _| {
                assert_eq!(y.s.blood.craze_count_and_age(), ((start + 1).min(5), 3_000));
                mass += p;
                Ok(())
            })
            .unwrap();
            close(mass, 1.);
        }
    }
}

#[test]
fn both_strike_choices_share_without_changing_a_single_damage_total() {
    let build = |choice, passive, rend: bool| {
        let mut ids = vec![
            choice, passive, 112284, 112281, 119139, 112274, 112271, 136074, 112224, 112275, 136076,
        ];
        if rend {
            ids.push(137472);
        }
        let mut m = model(&ids);
        m.set_slayer_timing(SlayerTiming::M70).unwrap();
        m
    };
    let mut list = [
        build(123770, 117383, false),
        build(117384, 123409, false),
        build(123770, 123409, true),
        build(117384, 117383, true),
    ];
    let run = |m: &[Horizon], workers| {
        Horizon::compare(m, 27_123_456, 5131, 128, workers)
            .unwrap()
            .0
    };
    let mut expected = list.each_ref().map(|m| run(std::slice::from_ref(m), 1)[0]);
    assert!(expected[0].unhinged_dps > 0.);
    assert!(expected[1].unhinged_dps > expected[0].unhinged_dps);
    for _ in 0..4 {
        assert!(list.iter().all(|m| m.share(&list[0]) == Some(1.)));
        assert_eq!(run(&list, 3), expected);
        assert_eq!(run(&list[..2], 1), expected[..2]);
        list.rotate_left(1);
        expected.rotate_left(1);
    }
}

#[test]
fn the_single_target_list_leaves_clap_avatar_and_driverless_demise_inactive() {
    let ids = [112281, 119139, 112205, 112285, 117385, 117406];
    let base = model(&[112281, 119139]);
    let extra = model(&ids);
    // Compare separate requests, so identity cannot be inferred by reuse.
    let one = |m| Horizon::compare(&[m], 30_000_000, 5101, 128, 2).unwrap().0[0];
    let expected = one(base);
    assert_eq!(one(extra), expected);
    let b = super::super::tests::build(&ids);
    assert!(Horizon::prepare_slayer_pull(
        &[super::super::tests::candidate(&b)],
        crate::fury::rotation::hybrid::Pull::default(),
        1
    )
    .is_err());
}
