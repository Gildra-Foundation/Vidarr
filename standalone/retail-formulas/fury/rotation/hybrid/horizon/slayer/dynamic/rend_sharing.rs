use super::super::tests::candidate;
use super::*;
use crate::fury::{rotation::hybrid::Pull, Fury};

#[test]
fn thunder_rend_keeps_the_original_conductivity_denominator() {
    let build = |bonus: bool| {
        let ids = [
            112261, 112265, 112277, 117400, 117402, 117404, 112205, 117413, 137472,
        ]
        .into_iter()
        .chain(bonus.then_some(136069))
        .map(|k| (k, 1))
        .collect::<Vec<_>>();
        Fury::new(&ids).unwrap()
    };
    let a = build(false);
    let b = build(true);
    for race in ["orc", "pandaren"] {
        let mut models = Horizon::prepare_thane_variable_pull(
            &[&a, &b].map(|b| Candidate {
                race,
                ..candidate(b)
            }),
            Pull::default(),
            2,
        )
        .unwrap();
        for m in &mut models {
            m.set_variable_timing(SlayerTiming::M70).unwrap();
        }
        assert!(models[0].phases[0].phases.up.thunder_rend.is_some());
        for reverse in [false, true] {
            if reverse {
                models.reverse();
            }
            let q = models[0].share(&models[1]).unwrap();
            assert!(if reverse { q < 1. } else { q > 1. });
            for (seed, duration) in [(737, 23000000), (314, 14950000), (685, 37620000)] {
                let solve =
                    |m: &[Horizon], n| Horizon::compare(m, duration, seed, 32, n).unwrap().0;
                let rows = solve(&models, 3);
                assert_eq!(rows, solve(&models, 1));
                for (i, model) in models.iter().enumerate() {
                    let alone = solve(std::slice::from_ref(model), 1)[0];
                    let row = rows[i];
                    assert!(alone.rend_dps > 0. && alone.lightning_dps > 0.);
                    for (field, l, r) in [
                        ("lightning", row.lightning_dps, alone.lightning_dps),
                        ("rend", row.rend_dps, alone.rend_dps),
                        ("total", row.dps, alone.dps),
                        (
                            "last",
                            row.final_interval_damage,
                            alone.final_interval_damage,
                        ),
                        ("se", row.standard_error, alone.standard_error),
                    ] {
                        assert!(
                            (l - r).abs() < 1e-10 * r.abs().max(1.),
                            "{race} {reverse} {seed} {i} {field} {l} vs {r}"
                        );
                    }
                }
            }
        }
    }
}
