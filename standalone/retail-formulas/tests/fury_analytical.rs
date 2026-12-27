use retail_formulas::{
    fury::{analytical::Failure, equipped::ItemStats, Fury, StrikePlan},
    ratings::Attributes,
    Error,
};

fn close(value: f64, expected: f64) {
    assert!(
        (value - expected).abs() <= 1e-10 * expected.abs().max(1.),
        "{value} != {expected}"
    );
}

#[test]
fn untalented_rotation_matches_closed_form() {
    let f = Fury::new(&[]).unwrap();
    let r = f.two_strikes("pandaren", &[], false, [100., 90.]).unwrap();
    // At 0% haste a 4s proc never reaches the next BT at 4.5s. It reaches
    // both free GCDs. A single charge takes 8s, so RB fits every other cycle.
    close(r.bloodthirst_per_second, 1. / 4.5);
    close(r.raging_blow_per_second, 1. / 9.);
    close(r.enrage_uptime, 0.30 * 4. / 4.5);
    let base = f64::from(Attributes::base(72, 24).unwrap().strength);
    let plan = StrikePlan::prepare(base + 600., base + 540., 8., 0, 0).unwrap();
    close(
        r.bloodthirst_dps,
        plan.direct(23881, false).unwrap() * 1.05 / 4.5,
    );
    let both = |active| plan.direct(96103, active).unwrap() + plan.direct(85384, active).unwrap();
    close(
        r.raging_blow_dps,
        (0.7 * both(false) + 0.3 * both(true)) * 1.05 / 9.,
    );
}

#[test]
fn critical_extension_crosses_exactly_one_bloodthirst_boundary() {
    let f = Fury::new(&[(112292, 1)]).unwrap();
    let r = f.two_strikes("pandaren", &[], false, [100., 90.]).unwrap();
    // Exactly 4.5s expires at BT. Only a proc AND crit leaves 0.5s.
    // On a failed refresh an existing buff still receives the extension.
    let carry = 0.30 * 0.10;
    close(
        r.enrage_uptime,
        0.30 + carry * 0.70 * (0.5 + 0.9 * 0.5 + 0.1 * 1.) / 4.5,
    );
    let base = f64::from(Attributes::base(72, 24).unwrap().strength);
    let plan = StrikePlan::prepare(base + 600., base + 540., 8., 0, 0).unwrap();
    let expected = (1. - carry) * plan.direct(23881, false).unwrap()
        + carry * plan.direct(23881, true).unwrap();
    close(r.bloodthirst_dps, expected * 1.10 / 4.5);
}

#[test]
fn joint_refunds_change_cast_rates_and_both_hands_contribute() {
    let build = |entries: &[(u32, u8)], oh| {
        Fury::new(entries)
            .unwrap()
            .two_strikes("dwarf", &[], false, [100., oh])
            .unwrap()
    };
    let ordinary = build(&[(112259, 1)], 90.);
    let wrath = build(&[(112259, 1), (112255, 1)], 90.);
    let fresh = build(&[(112259, 1), (112255, 1), (112268, 1)], 90.);
    let stronger = build(&[(112259, 1), (112255, 1), (112268, 1)], 120.);
    assert!(ordinary.raging_blow_per_second < wrath.raging_blow_per_second);
    assert!(wrath.raging_blow_per_second < fresh.raging_blow_per_second);
    close(fresh.enrage_uptime, 0.45 * 4. / 4.5);
    close(fresh.bloodthirst_dps, stronger.bloodthirst_dps);
    close(
        fresh.raging_blow_per_second,
        stronger.raging_blow_per_second,
    );
    assert!(stronger.raging_blow_dps > fresh.raging_blow_dps);
}

#[test]
fn static_rating_changes_are_deterministic_and_unknown_effects_are_rejected() {
    let f = Fury::new(&[
        (112259, 1),
        (112255, 1),
        (112292, 2),
        (112296, 2),
        (112268, 1),
        (112266, 2),
        (112299, 2),
    ])
    .unwrap();
    let run = |haste| {
        f.two_strikes(
            "pandaren",
            &[ItemStats {
                ratings: [600., haste, 1000., 110.],
                ..Default::default()
            }],
            true,
            [100., 90.],
        )
        .unwrap()
    };
    let baseline = run(1000.);
    assert_eq!(baseline, run(1000.));
    assert!(run(1100.).bloodthirst_per_second > baseline.bloodthirst_per_second);
    assert_eq!(
        Fury::new(&[(112267, 1)])
            .unwrap()
            .two_strikes("dwarf", &[], false, [100., 90.]),
        Err(Failure::UnsupportedTalent(112267))
    );
    assert_eq!(
        f.two_strikes("dwarf", &[], false, [100., f64::NAN]),
        Err(Failure::Formula(Error::Stats))
    );
}

#[test]
fn wrath_damage_requires_enrage_even_when_the_refund_is_disabled() {
    // One charge without Improved Raging Blow isolates the damage modifier.
    // The following RB sees the most recent BT proc with probability 0.30.
    let f = Fury::new(&[(112255, 1)]).unwrap();
    let r = f.two_strikes("pandaren", &[], false, [100., 90.]).unwrap();
    let base = f64::from(Attributes::base(72, 24).unwrap().strength);
    let plan = StrikePlan::prepare(base + 600., base + 540., 8., 0, 0).unwrap();
    let both = |active| plan.direct(96103, active).unwrap() + plan.direct(85384, active).unwrap();
    close(
        r.raging_blow_dps,
        (0.7 * both(false) + 0.3 * both(true) * 1.15) * 1.05 / 9.,
    );
}
