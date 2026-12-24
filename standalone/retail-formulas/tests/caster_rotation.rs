use retail_formulas::caster_rotation::Rotation;

#[test]
fn complete_chains_preserve_proc_states_periodics_and_summons() {
    for (spec, action, dot, pet) in [
        (63, "pyroblast", "ignite", Some("arcane_phoenix")),
        (64, "ice_lance", "ray_of_frost", None),
        (
            258,
            "shadow_word_madness",
            "vampiric_touch",
            Some("thing_from_beyond"),
        ),
        (265, "unstable_affliction", "agony", Some("darkglare")),
        (266, "hand_of_guldan", "soul_anathema", Some("wild_imp")),
    ] {
        let plan = Rotation::stock(spec).unwrap();
        assert!(plan.states.iter().any(|s| s.buffs != 0));
        if spec >= 258 {
            assert!(plan.states.iter().any(|s| s.resource > 0))
        }
        let stock = plan.estimate(4096, 42, false).unwrap();
        let other = plan.estimate(4096, 42, true).unwrap();
        assert_eq!(stock.actions, other.actions);
        assert!(stock.actions[action] > 1.);
        assert!((stock.mean_seconds - 180.).abs() < 3.);
        assert!(stock.dps > other.dps && other.dps > 0.);
        let sources = || plan.sources.iter().zip(stock.per_source.iter());
        assert!(sources().any(|(s, d)| s.periodic && s.action == dot && *d > 0.));
        if let Some(pet) = pet {
            assert!(sources().any(|(s, d)| s.pet == Some(pet) && *d > 0.));
        }
        assert!(sources().any(|(s, d)| s.action == "rune_of_unleashed_fire" && *d > 0.));
        assert_eq!(stock.dps, stock.per_source.iter().sum::<f64>());
        assert_eq!(
            stock.per_source,
            plan.estimate(4096, 42, false).unwrap().per_source
        );
    }
}

#[test]
fn no_fallback_for_other_specs_or_empty_trials() {
    assert!(Rotation::stock(267).is_err());
    assert!(Rotation::stock(63).unwrap().estimate(0, 0, false).is_err());
}
