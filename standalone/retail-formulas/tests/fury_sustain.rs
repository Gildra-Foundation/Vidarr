use retail_formulas::{
    fury::{analytical::Failure, Fury},
    stock::Weapon,
};

fn close(a: f64, b: f64) {
    assert!((a - b).abs() < 1e-9, "{a} != {b}");
}
fn weapon() -> Weapon {
    Weapon {
        min: 300.,
        max: 420.,
        speed: 3.6,
        dps: 100.,
    }
}

#[test]
fn steady_balance_matches_independent_rage_and_enrage_equations() {
    let w = weapon();
    for (refund, focus) in [(false, false), (true, false), (true, true)] {
        let mut entries = vec![(112277, 1)];
        if refund {
            entries.push((112216, 1));
        }
        if focus {
            entries.push((112272, 1));
        }
        let f = Fury::new(&entries).unwrap();
        let r = f.rampage_sustain("pandaren", &[], false, [&w, &w]).unwrap();
        // 9.5 per successful pair, with 81% hit per hand. At this speed
        // Enrage covers exactly one more pair following each Rampage.
        // Focus in Chaos then returns the otherwise missed 19% on that pair.
        let incoming = 9.5 * 0.81 / 3.6;
        let effective_cost =
            80. - if refund { 8. * 0.20 } else { 0. } - if focus { 9.5 * 0.19 } else { 0. };
        let rate = incoming / effective_cost;
        close(r.uses_per_second, rate);
        close(r.spent_per_second, 80. * rate);
        close(r.enrage_uptime, 4. * rate);
        close(r.wasted_per_second, 0.);
        close(
            r.generated_per_second + r.refunded_per_second,
            r.spent_per_second,
        );
        assert!(r.states > 128 && r.weapon_dps > 0. && r.rampage_dps > 0.);
    }
}

#[test]
fn unequal_speeds_and_unmodelled_haste_never_use_the_synchronized_control() {
    let w = weapon();
    let other = Weapon {
        speed: 2.6,
        ..weapon()
    };
    let f = Fury::new(&[(112277, 1)]).unwrap();
    assert!(f
        .rampage_sustain("dwarf", &[], false, [&w, &other])
        .is_err());
    let f = Fury::new(&[(112277, 1), (112267, 1)]).unwrap();
    assert_eq!(
        f.rampage_sustain("dwarf", &[], false, [&w, &w])
            .unwrap_err(),
        Failure::UnsupportedTalent(112267)
    );
}
