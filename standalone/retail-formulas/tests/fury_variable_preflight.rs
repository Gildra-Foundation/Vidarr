//! The variable talent guard is available without a target, gear or draws.
#[allow(dead_code)]
#[path = "../examples/support/catalog.rs"]
mod catalog;
#[allow(dead_code)]
#[path = "../examples/support/mid.rs"]
mod mid;
#[path = "../examples/support/thane.rs"]
mod thane;

use retail_formulas::{
    fury::{
        analytical::Failure,
        priority::Branch::{Slayer, Thane},
        rotation::hybrid::Horizon,
        Fury,
    },
    Error,
};

#[test]
fn every_catalog_variant_is_admitted_only_for_its_hero_tree() {
    for (base, level, hero, branch, other, count) in [
        (thane::selected(), 81, 61, Thane, Slayer, 46),
        (mid::speed_profile(1).entries, 90, 60, Slayer, Thane, 40),
        (mid::speed_profile(2).entries, 90, 60, Slayer, Thane, 40),
    ] {
        let cases = catalog::variants(&base, hero);
        assert_eq!(cases.len(), count);
        for (key, mut entries) in cases {
            for _ in 0..2 {
                let b = Fury::at_level(&entries, level).unwrap();
                assert_eq!(
                    b.check_variable_talents(branch),
                    Ok(()),
                    "{branch:?} {key:?}"
                );
                assert_eq!(
                    b.check_variable_talents(other),
                    Err(Failure::Formula(Error::Entry))
                );
                entries.reverse();
            }
        }
    }
}

#[test]
fn the_guard_and_preparation_reject_the_same_incomplete_builds() {
    for (branch, root) in [(Thane, 117400), (Slayer, 117411)] {
        let missing = Fury::new(&[]).unwrap();
        assert_eq!(
            missing.check_variable_talents(branch),
            Err(Failure::Formula(Error::Entry))
        );
        // Missing Recklessness, an invalid Berserker progression, and
        // unsupported Omnium runes exercise three different reasons.
        for (entries, blocker) in [
            (vec![(root, 1), (119139, 1)], 119139),
            (vec![(root, 1), (112281, 1), (137002, 1)], 137002),
            (vec![(root, 1), (136822, 1), (136823, 1)], 136822),
            (vec![(root, 1), (136823, 1), (136822, 1)], 136823),
        ] {
            if blocker == 119139 && branch == Thane {
                // Inactive on the variable Thane path without a cast.
                let mut valid = entries;
                valid.extend([(112261, 1), (112265, 1), (112277, 1)]);
                let b = thane::control(&valid, 0);
                assert_eq!(b.check_variable_talents(branch), Ok(()));
                assert!(Horizon::prepare_thane_variable_charge(&[thane::candidate(&b)], 1).is_ok());
                continue;
            }
            let b = thane::control(&entries, 0);
            let guard = b.check_variable_talents(branch);
            assert_eq!(guard, Err(Failure::UnsupportedTalent(blocker)));
            let candidates = [thane::candidate(&b)];
            let result = match branch {
                Thane => Horizon::prepare_thane_variable_charge(&candidates, 1),
                Slayer => Horizon::prepare_slayer_variable_charge(&candidates, 1),
            };
            assert_eq!(result.map(|_| ()), guard);
        }
    }
}

#[test]
fn variable_support_cannot_enable_temporary_haste_on_the_fixed_clock() {
    for (branch, root) in [(Thane, 117400), (Slayer, 117411)] {
        let b = Fury::at_level(&[(root, 1), (112224, 2)], 81).unwrap();
        assert_eq!(b.check_variable_talents(branch), Ok(()));
        let candidates = [thane::candidate(&b)];
        let fixed = match branch {
            Thane => Horizon::prepare_charge(&candidates, 1),
            Slayer => Horizon::prepare_slayer_charge(&candidates, 1),
        };
        assert_eq!(fixed.err(), Some(Failure::UnsupportedTalent(112224)));
    }
}
