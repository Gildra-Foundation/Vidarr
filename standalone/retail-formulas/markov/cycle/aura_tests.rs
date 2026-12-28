use super::{balance, Band, Error, Outcome};

const COUNT: usize = 7;
const UNIT: u64 = 500_000;
const MANUAL: u64 = 1_250_000;
const TRIGGER: u64 = 1_125_000;
const MAX_DELAY: usize = 2;
const BANDS: [Band<bool>; 2] = [
    Band {
        mode: true,
        power: 1,
        shared_before: None,
    },
    Band {
        mode: false,
        power: COUNT - 1,
        shared_before: None,
    },
];

fn seconds(t: u64) -> f64 {
    t as f64 / 1e6
}

fn holding(s: bool) -> u64 {
    if s {
        2 * UNIT
    } else {
        UNIT
    }
}

fn successors(s: bool, first: bool) -> [(bool, f64); 2] {
    let p = match (s, first) {
        (false, false) => 0.375,
        (true, false) => 0.75,
        (false, true) => 0.625,
        (true, true) => 0.25,
    };
    [(true, p), (false, 1. - p)]
}

fn chances(s: bool) -> [f64; 2] {
    if s {
        [0.125, 0.25]
    } else {
        [0.25, 0.125]
    }
}

// Manual uses, single and double grants, active seconds, an active-only
// decision count, and a reward correlated with successor and active time.
type Row = Vec<Outcome<bool, 6>>;
fn law(s: bool, first: bool) -> Result<Row, Error> {
    let [p, q] = if first { [0., 0.] } else { chances(s) };
    let up = seconds(holding(s)) * (f64::from(first) + p + q);
    Ok(successors(s, first)
        .map(|(next, probability)| Outcome {
            next,
            probability,
            seconds: seconds(holding(s)),
            rewards: [
                f64::from(first),
                p,
                q,
                up,
                f64::from(first && s),
                up * f64::from(next),
            ],
        })
        .into())
}

fn starts(mean: &[f64; 6]) -> [f64; 2] {
    [mean[1], mean[2]]
}

fn active(s: bool, remaining: u64) -> Result<Row, Error> {
    assert!(remaining > 0 && remaining <= holding(s));
    let up = seconds(remaining);
    Ok(successors(s, false)
        .map(|(next, probability)| Outcome {
            next,
            probability,
            seconds: seconds(holding(s)),
            rewards: [0., 0., 0., up, f64::from(s), up * f64::from(next)],
        })
        .into())
}

// Independent expanded law. Retain the exact duration after the entire
// holding interval, even when it ends after the renewal boundary.
fn expanded((s, left): (bool, u64), first: bool) -> Result<Vec<Outcome<(bool, u64), 6>>, Error> {
    let before = left + if first { MANUAL } else { 0 };
    let [p, q] = if before == 0 { chances(s) } else { [0., 0.] };
    let mut row = Vec::new();
    for (count, weight) in [1. - p - q, p, q].into_iter().enumerate() {
        if weight == 0. {
            continue;
        }
        let duration = before + count as u64 * TRIGGER;
        let up = seconds(duration.min(holding(s)));
        for (next, probability) in successors(s, first) {
            row.push(Outcome {
                next: (next, duration.saturating_sub(holding(s))),
                probability: weight * probability,
                seconds: seconds(holding(s)),
                rewards: [
                    f64::from(first),
                    f64::from(count == 1),
                    f64::from(count == 2),
                    up,
                    f64::from(before > 0 && s),
                    up * f64::from(next),
                ],
            });
        }
    }
    Ok(row)
}

#[test]
fn conditional_aura_matches_explicit_reserve_across_manual_casts_and_overshoot() {
    // Both durations have fractional units. The shortest valid cycle
    // allows a double grant near the cut to extend the next manual aura.
    assert_eq!(COUNT as u64 * UNIT, MANUAL + 2 * TRIGGER);
    let full = balance(&[(false, 0)], &BANDS, UNIT, 1, MAX_DELAY, expanded).unwrap();
    let shared = balance(&[false], &BANDS, UNIT, 1, MAX_DELAY, law).unwrap();
    assert!(full.seconds > seconds(COUNT as u64 * UNIT));
    assert!(full
        .states
        .iter()
        .zip(&full.mass)
        .any(|(&(_, left), &p)| left > 0 && p > 0.));
    let mut partial = false;
    let rates = shared
        .aura(UNIT, MANUAL, TRIGGER, starts, |s, remaining| {
            partial |= remaining < holding(s);
            active(s, remaining)
        })
        .unwrap();
    assert!(partial);
    let repeated = shared.aura(UNIT, MANUAL, TRIGGER, starts, active).unwrap();
    assert_eq!(rates.per_second, repeated.per_second);
    assert_eq!(rates.states, 2);
    assert!(full.rates.states > rates.states);
    assert!(rates.residual < 1e-10);
    assert!((full.seconds - shared.seconds).abs() < 1e-11);
    for (a, b) in full.rates.per_second.into_iter().zip(rates.per_second) {
        assert!(a > 0. && (a - b).abs() < 1e-10, "expanded {a}, shared {b}");
    }
    let [manual, one, two, up, ..] = rates.per_second;
    assert!((up - manual * seconds(MANUAL) - (one + 2. * two) * seconds(TRIGGER)).abs() < 1e-10);
}

#[test]
fn reject_aura_feedback_into_transition_probabilities_or_holding_times() {
    for change_time in [false, true] {
        let b = balance(&[false], &BANDS, UNIT, 1, MAX_DELAY, law).unwrap();
        let result: Result<_, Error> = b.aura(UNIT, MANUAL, TRIGGER, starts, |s, remaining| {
            let mut row = active(s, remaining)?;
            if change_time {
                for e in &mut row {
                    e.seconds = seconds(3 * UNIT - holding(s));
                }
            } else {
                // Still normalized and with the original support.
                row[0].probability = 0.5;
                row[1].probability = 0.5;
            }
            Ok(row)
        });
        assert!(result.is_err());
    }
}

#[test]
fn reject_invalid_durations_and_unusable_grant_probabilities() {
    for (manual, trigger) in [(UNIT, TRIGGER), (MANUAL, UNIT), (MANUAL, TRIGGER + 1)] {
        let b = balance(&[false], &BANDS, UNIT, 1, MAX_DELAY, law).unwrap();
        assert!(b.aura(UNIT, manual, trigger, starts, active).is_err());
    }
    for weights in [[f64::NAN, 0.], [0., -0.1], [0.5, 0.5], [0.75, 0.5]] {
        let b = balance(&[false], &BANDS, UNIT, 1, MAX_DELAY, law).unwrap();
        assert!(b.aura(UNIT, MANUAL, TRIGGER, |_| weights, active).is_err());
    }
}
