use super::{balance, conditional, conditional_tail, Band, Error, Outcome};
use std::collections::BTreeSet;

const COUNT: usize = 13;
const TAIL: usize = 3;

fn mode(state: usize, degree: usize) -> usize {
    if degree >= COUNT - 3 {
        TAIL
    } else {
        (state + degree / 2) % 3
    }
}

fn row(s: usize, m: usize) -> Vec<Outcome<usize, 2>> {
    let p = (s + m + 1) as f64 / 16.;
    // Visit destinations out of index order. Each degree has a one-step
    // source, but the other two can skip a degree or overshoot the cut.
    [((s + 2) % 3, p), ((s + 1) % 3, 0.25), (s, 0.75 - p)]
        .map(|(next, probability)| Outcome {
            next,
            probability,
            seconds: (1 + (s + m) % 3) as f64 / 4.,
            rewards: [((s + 1) * next) as f64, ((m + 1) * (s + next)) as f64],
        })
        .into()
}

fn observe(
    s: usize,
    m: usize,
    mean: &[f64; 2],
    delay: u64,
    mark: usize,
) -> Result<(usize, [f64; 2]), Error> {
    // The last three degrees are long enough for every path to reset.
    let next = if m >= TAIL { 0 } else { (mark + m + s + 1) % 4 };
    Ok((
        next,
        [
            mean[0] * (mark + m) as f64,
            mean[1] * (mark + s) as f64 * delay as f64,
        ],
    ))
}

#[test]
fn conditional_product_matches_explicit_degrees_and_compiles_each_pair_once() {
    let bands: Vec<_> = (0..COUNT)
        .map(|degree| Band {
            mode: degree,
            power: 1,
            shared_before: None,
        })
        .collect();
    let mut expanded_calls = 0;
    let full = balance(&[0], &bands, 750_000, 3, 3, |s, degree| {
        expanded_calls += 1;
        Ok::<_, Error>(row(s, mode(s, degree)))
    })
    .unwrap();
    let mut calls = BTreeSet::new();
    let shared = conditional(&[0], COUNT, 750_000, 3, 3, mode, |s, m| {
        assert!(calls.insert((s, m)), "duplicate row ({s}, {m})");
        Ok::<_, Error>(row(s, m))
    })
    .unwrap();
    assert_eq!(expanded_calls, 3 * COUNT);
    assert_eq!(calls.len(), 3 * 4);
    assert_eq!(shared.rates.transitions, 3 * calls.len());
    assert_eq!(full.rates.transitions, 3 * expanded_calls);
    assert_eq!(shared.rates.states, 3);
    assert_eq!(full.states, shared.states);
    assert!(full.rates.residual < 1e-10 && shared.rates.residual < 1e-10);
    assert!(full.seconds > COUNT as f64 / 4.);
    assert!((full.seconds - shared.seconds).abs() < 1e-12);
    for (a, b) in full.mass.iter().zip(&shared.mass) {
        assert!((a - b).abs() < 1e-12);
    }
    let expected = full
        .observe(0, |s, degree, mean, delay, mark| {
            observe(s, mode(s, degree), mean, delay, mark)
        })
        .unwrap();
    let actual = shared.observe(0, observe).unwrap();
    for i in 0..2 {
        assert!((full.rates.per_second[i] - shared.rates.per_second[i]).abs() < 1e-12);
        assert!(expected[i] > 0. && (expected[i] - actual[i]).abs() < 1e-12);
    }
}

#[test]
fn constant_tail_preserves_rates_marks_and_overshoot() {
    for start in [0, 7] {
        // The mode can differ between states in the same tail.
        let select = |s, d| if d < start { mode(s, d) } else { TAIL + s };
        let law = |s, m| Ok::<_, Error>(row(s, m));
        let full = conditional(&[0], COUNT, 750_000, 3, 3, select, law).unwrap();
        let tail = conditional_tail(&[0], start..COUNT, 750_000, 3, 3, select, law).unwrap();
        assert!(full.seconds > COUNT as f64 / 4.);
        assert!((full.seconds - tail.seconds).abs() < 1e-12);
        let expected = full.observe(0, observe).unwrap();
        let actual = tail.observe(0, observe).unwrap();
        for i in 0..2 {
            assert!((full.rates.per_second[i] - tail.rates.per_second[i]).abs() < 1e-12);
            assert!((expected[i] - actual[i]).abs() < 1e-12);
        }
    }
}

#[test]
fn reject_reversed_tail_and_mode_change_in_one_reachable_state() {
    let run = |start, change| {
        let select = |s, d| if s == 2 && d == change { 0 } else { TAIL };
        conditional_tail(&[0], start..COUNT, 750_000, 3, 3, select, |s, m| {
            Ok::<_, Error>(row(s, m))
        })
    };
    assert!(matches!(run(COUNT + 1, COUNT), Err(Error::InvalidLaw)));
    assert!(matches!(run(7, COUNT - 1), Err(Error::InvalidLaw)));
}

#[test]
fn sparse_degrees_preserve_the_weight_of_an_overshoot() {
    // At degree two the two equally weighted states select different
    // modes. One returns exactly at the cut, the other one second late.
    let b = conditional(&[0], 6, 1_000_000, 1, 4, mode, |s, m| {
        let edge = |next, probability, seconds| Outcome {
            next,
            probability,
            seconds,
            rewards: [m as f64],
        };
        Ok::<_, Error>(match (s, m) {
            (0, 0) => vec![edge(1, 0.5, 2.), edge(2, 0.5, 2.)],
            (1, 2) => vec![edge(0, 1., 4.)],
            (2, 0) => vec![edge(2, 1., 2.)],
            (2, 1) => vec![edge(0, 1., 3.)],
            _ => panic!("unreachable row ({s}, {m})"),
        })
    })
    .unwrap();
    assert_eq!(b.seconds, 6.5);
    assert_eq!(b.rates.per_second, [1.5 / 6.5]);
}

#[test]
fn reject_a_bad_delay_only_reachable_in_the_next_cycle() {
    // Only the second pass at degree zero reaches state 1 there.
    let result = conditional(&[0], 1, 750_000, 3, 3, mode, |s, m| {
        let mut outcomes = row(s, m);
        if s == 1 {
            outcomes[0].seconds = 1.;
        }
        Ok::<_, Error>(outcomes)
    });
    assert!(matches!(result, Err(Error::InvalidLaw)));
}

#[test]
fn connected_union_can_have_two_closed_classes_at_the_cut() {
    // Both actions flip the state. Each two-degree product returns it
    // to its origin, so a zero residual cannot certify uniqueness.
    let result = conditional(&[0, 1], 2, 1_000_000, 1, 1, mode, |s, m| {
        Ok::<_, Error>(vec![Outcome {
            next: 1 - s,
            probability: 1.,
            seconds: 1.,
            rewards: [m as f64],
        }])
    });
    assert!(matches!(result, Err(Error::NonUniqueOrIllConditioned)));
}
