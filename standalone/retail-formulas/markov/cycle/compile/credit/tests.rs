use super::{accelerated, Band, Error, Outcome};
use crate::markov::stationary;

const UNIT: u64 = 250_000;
const SECONDS: f64 = 0.25;

fn band(mode: u8, power: usize) -> Band<u8> {
    Band {
        mode,
        power,
        shared_before: None,
    }
}

fn close(a: f64, b: f64) {
    assert!((a - b).abs() < 1e-10, "{a} vs {b}");
}

fn credit(s: bool, mode: u8) -> u64 {
    if s {
        (u64::from(mode) + 1) * UNIT / 2
    } else {
        0
    }
}

fn law(s: bool, mode: u8) -> Vec<Outcome<bool, 2>> {
    let p = if s { 0.25 } else { 0.75 };
    // Two branches share a destination and give different rewards.
    [
        (true, p, 2.),
        (false, (1. - p) / 2., 3.),
        (false, (1. - p) / 2., 7.),
    ]
    .map(|(next, probability, amount)| Outcome {
        next,
        probability,
        seconds: SECONDS,
        rewards: [f64::from(mode == 0), amount * f64::from(mode + 1)],
    })
    .into()
}

#[test]
fn variable_prices_match_the_explicit_joint_chain_on_both_sides_of_a_tie() {
    // No return before the third decision. Equal elapsed times can have
    // different remaining cooldowns. A one-microsecond change
    // at the deadline must move the exact ties to the correct side.
    for deadline in [5 * UNIT - 1, 5 * UNIT, 5 * UNIT + 1] {
        let count = deadline.div_ceil(UNIT) as usize;
        let bands = [band(0, 1), band(1, 2), band(2, count - 3)];
        let b = accelerated(&[false], &bands, UNIT, deadline, |s, m| {
            Ok::<_, Error>((law(s, m), credit(s, m)))
        })
        .unwrap();
        assert!(b.seconds >= 3. * SECONDS && b.seconds < deadline as f64 / 1e6);
        for memory in 1..=3 {
            let mask = (1u8 << memory) - 1;
            let mark_law = |s: bool, mode, r: &[f64; 2], delay, mark: u8| {
                assert_eq!(delay, 1);
                Ok::<_, Error>((
                    ((mark << 1) | u8::from(s)) & mask,
                    [
                        r[1] * f64::from(mark.count_ones().pow(2)),
                        f64::from(mark) * f64::from(s && mode == 0),
                    ],
                ))
            };
            let observed = b.observe_periodic(0u8, memory, mark_law).unwrap();
            let fast = b
                .observe_regular(
                    0u8,
                    memory,
                    |s, m, r, h| mark_law(s, m, r, 1, h).map(|v| v.0),
                    mark_law,
                )
                .unwrap();
            close(observed[0], fast[0]);
            close(observed[1], fast[1]);

            // Independent clock: elapsed time and total spend are separate
            // state coordinates. No packed classes or renewal kernel.
            let exact = stationary((false, 0u64, 0u64, 0u8), |(s, time, spent, history)| {
                let mode = if time == 0 {
                    0
                } else if time < 3 * UNIT {
                    1
                } else {
                    2
                };
                let elapsed = time + UNIT;
                let saved = credit(s, mode);
                let total = spent + saved;
                let advance = elapsed + total;
                let (t, c) = if advance >= deadline {
                    (0, 0)
                } else {
                    (elapsed, total)
                };
                let next_history = (2 * history + u8::from(s)) % (mask + 1);
                law(s, mode)
                    .into_iter()
                    .map(|edge| Outcome {
                        next: (edge.next, t, c, next_history),
                        probability: edge.probability,
                        seconds: edge.seconds,
                        rewards: [
                            f64::from(time == 0),
                            edge.rewards[1],
                            saved as f64 / 1e6,
                            advance.saturating_sub(deadline) as f64 / 1e6,
                            edge.rewards[1] * f64::from(history.count_ones()).powi(2),
                            f64::from(history) * f64::from(s && time == 0),
                        ],
                    })
                    .collect()
            })
            .unwrap();
            let [starts, damage, reduction, excess, bonus, carried] = exact.rates;
            close(b.seconds, 1. / starts);
            close(b.rates.per_second[0], starts);
            close(b.rates.per_second[1], damage);
            close(b.clock.reduction, reduction);
            close(b.clock.excess, excess);
            close(observed[0], bonus);
            close(observed[1], carried);
            assert!(excess > 0. && carried > 0.);
            for (&s, &mass) in b.states.iter().zip(&b.mass) {
                let at_cut: f64 = exact
                    .probabilities
                    .iter()
                    .filter(|((state, t, _, _), _)| *state == s && *t == 0)
                    .map(|(_, p)| p)
                    .sum();
                close(mass, at_cut / (starts * exact.mean_seconds));
            }
        }
    }
}

fn deterministic(s: bool, next: bool) -> Vec<Outcome<bool, 1>> {
    vec![Outcome {
        next,
        probability: 1.,
        seconds: SECONDS,
        rewards: [f64::from(s)],
    }]
}

#[test]
fn first_row_can_discover_a_new_origin_even_with_unreachable_later_bands() {
    let b = accelerated(
        &[false],
        &[band(0, 1), band(1, 2)],
        UNIT,
        3 * UNIT,
        |s, m| {
            assert_eq!(m, 0);
            Ok::<_, Error>((deterministic(s, !s), if s { 4 * UNIT } else { 2 * UNIT }))
        },
    )
    .unwrap();
    assert_eq!(b.rates.states, 2);
    close(b.seconds, SECONDS);
    close(b.rates.per_second[0], 0.5 / SECONDS);
    close(b.clock.reduction, 3.);
    close(b.clock.excess, 1.);
    let rates = b
        .observe_periodic(false, 1, |s, _, _, _, last| {
            Ok::<_, Error>((s, [f64::from(s != last)]))
        })
        .unwrap();
    close(rates[0], 1. / SECONDS);
}

#[test]
fn immediate_and_late_returns_can_form_distinct_closed_classes() {
    // False returns immediately to false. True passes through false
    // and returns to true. The union of the physical rows is connected.
    let result = accelerated(
        &[false, true],
        &[band(0, 1), band(1, 1)],
        UNIT,
        2 * UNIT,
        |s, m| {
            let immediate = !s && m == 0;
            Ok::<_, Error>((deterministic(s, m == 1), if immediate { UNIT } else { 0 }))
        },
    );
    assert!(matches!(result, Err(Error::NonUniqueOrIllConditioned)));
}

#[test]
fn shared_attack_rows_do_not_imply_equal_reductions() {
    let mut second = band(1, 2);
    second.shared_before = Some((0, 2 * UNIT));
    let b = accelerated(&[false], &[band(0, 1), second], UNIT, 3 * UNIT, |s, m| {
        // Only the second occurrence of this self-loop grants credit.
        Ok::<_, Error>((deterministic(s, s), u64::from(m) * UNIT))
    })
    .unwrap();
    close(b.seconds, 2. * SECONDS);
    close(b.clock.reduction, 0.5);
    close(b.clock.excess, 0.);
}

#[test]
fn rejects_malformed_clock_and_invalid_rows_discovered_after_renewal() {
    let run = |power, bad_credit, bad_seconds| {
        accelerated(&[false], &[band(0, power)], UNIT, 2 * UNIT, |s, _| {
            let mut edges = deterministic(s, !s);
            if s {
                edges[0].seconds = bad_seconds;
            }
            Ok::<_, Error>((edges, if s { bad_credit } else { UNIT }))
        })
    };
    for bad in [
        run(1, 0, SECONDS),
        run(3, 0, SECONDS),
        run(2, u64::MAX, SECONDS),
        run(2, 0, 2. * SECONDS),
    ] {
        assert!(matches!(bad, Err(Error::InvalidLaw)));
    }
}

#[test]
fn a_possible_early_cut_must_not_discard_a_live_rolling_reward() {
    let b = accelerated(
        &[false],
        &[band(0, 1), band(1, 4)],
        UNIT,
        5 * UNIT,
        |s, m| {
            let mut edges = law(s, m);
            for edge in &mut edges {
                edge.rewards[0] = f64::from(m == 0);
            }
            Ok::<_, Error>((edges, credit(s, m)))
        },
    )
    .unwrap();
    // Every return takes at least three decisions. Some take exactly three.
    assert_eq!(
        b.require_expired(UNIT, |r| if r[0] > 0. { 3 * UNIT } else { 0 }),
        Ok(())
    );
    assert_eq!(
        b.require_expired(UNIT, |r| if r[0] > 0. { 3 * UNIT + 1 } else { 0 }),
        Err(Error::InvalidLaw)
    );
}

#[test]
fn a_long_branch_after_an_early_exit_cannot_freeze_a_rolling_reward() {
    // At the cut a short cycle and a five-unit cycle alternate. Only
    // the long branch starts a four-unit effect. Its second node again
    // lies outside the last decision needed for the boundary law.
    let b = accelerated(
        &[false],
        &[band(0, 1), band(1, 4)],
        UNIT,
        5 * UNIT,
        |s, m| {
            let short = m == 0 && s;
            Ok::<_, Error>((
                deterministic(m == 0 && !s, !short),
                if short { 4 * UNIT } else { 0 },
            ))
        },
    )
    .unwrap();
    b.require_expired(UNIT, |r| r[0] as u64 * 4 * UNIT).unwrap();
    let [uptime] = b
        .observe_regular(
            0u8,
            1,
            |_, _, r, mark| Ok((mark + 4 * r[0] as u8).saturating_sub(1)),
            |_, _, r, _, mark| {
                let active = mark + 4 * r[0] as u8;
                Ok::<_, Error>((active.saturating_sub(1), [f64::from(active > 0) * SECONDS]))
            },
        )
        .unwrap();
    close(uptime, 4. / 6.);
}

#[test]
fn batched_columns_match_sparse_products_and_clear_reused_buffers() {
    use crate::markov::cycle::strips::Strips;
    for deadline in [8 * UNIT - 1, 8 * UNIT, 8 * UNIT + 1] {
        let bands = [
            band(0, 1),
            band(1, 2),
            band(2, deadline.div_ceil(UNIT) as usize - 3),
        ];
        let b = accelerated(&[false, true], &bands, UNIT, deadline, |s, m| {
            Ok::<_, Error>((law(s, m), credit(s, m)))
        })
        .unwrap();
        let p = &b.product;
        let mut plan = Strips::new(p, 2).unwrap();
        for x in [[1., 0.], [0.2, 0.8], [0., 1.], [0., 0.], [0.5, 0.5]] {
            let got = plan.apply(p, &x);
            let want = p.apply(&x, None);
            for (v, w) in got.into_iter().zip(want) {
                close(v, w);
            }
        }
    }
}

#[test]
fn fine_credit_denominations_keep_the_sparse_product() {
    use crate::markov::cycle::strips::Strips;
    let unit = 90 * UNIT;
    let b = accelerated(&[false], &[band(0, 2)], unit, 2 * unit, |s, _| {
        let mut edges = deterministic(s, !s);
        edges[0].seconds = unit as f64 / 1e6;
        Ok::<_, Error>((edges, 1))
    })
    .unwrap();
    assert!(Strips::new(&b.product, b.states.len()).is_none());
    close(b.seconds, 180. * SECONDS);
}

#[test]
fn fractional_delays_and_credits_match_explicit_clocks_and_rolling_marks() {
    use crate::markov::cycle::{accelerated_delayed, strips::Strips};
    // UNIT is not divisible by three. Twelve consecutive one-third
    // holds must reach the exact tie, without losing four microseconds.
    for long in 1..=6u64 {
        for deadline in [4 * UNIT - 1, 4 * UNIT, 4 * UNIT + 1] {
            let count = (3 * deadline).div_ceil(UNIT) as usize;
            let bands = [band(0, 1), band(1, 3), band(2, count - 4)];
            let hold = |s| if s { long } else { 1 };
            // Same reduction at both possible holding times at activation.
            let save = |s: bool, m: u8| if s && m != 0 { UNIT / 2 } else { 0 };
            let b = accelerated_delayed(&[false], &bands, UNIT, 3, 6, deadline, |s, m| {
                let mut row = law(s, m);
                for e in &mut row {
                    e.seconds = ((hold(s) * UNIT + 1) / 3) as f64 / 1e6;
                }
                Ok::<_, Error>((row, save(s, m)))
            })
            .unwrap();
            if long > 1 {
                assert!(Strips::new(&b.product, 2).is_none());
            }
            // Even the shortest branch exceeds four degrees. At least
            // the all-false branch exits before fourteen degrees.
            b.require_expired(UNIT, |r| if r[0] > 0. { 4 * UNIT } else { 0 })
                .unwrap();
            assert_eq!(
                b.require_expired(UNIT, |r| if r[0] > 0. { 14 * UNIT } else { 0 }),
                Err(Error::InvalidLaw)
            );
            // Only a true state at activation applies this short mark.
            let [bonus] = b
                .observe(0u64, |s, m, r, d, left| {
                    assert_eq!(d, hold(s));
                    let active = if m == 0 && s { 4 } else { left };
                    Ok::<_, Error>((active.saturating_sub(d), [r[1] * active.min(d) as f64]))
                })
                .unwrap();

            // Explicit expanded chain. Store total elapsed degrees, saved
            // microseconds and the mark separately from the Boolean state.
            let reference = stationary((false, 0u64, 0u64, false), |(s, age, saved, marked)| {
                let m = match age {
                    0 => 0,
                    1..=3 => 1,
                    _ => 2,
                };
                let end = age + hold(s);
                let credit = saved + save(s, m);
                let passed = end * UNIT + 3 * credit;
                let active = if age == 0 { s } else { marked };
                law(s, m)
                    .into_iter()
                    .map(|e| Outcome {
                        next: if passed >= 3 * deadline {
                            (e.next, 0, 0, false)
                        } else {
                            (e.next, end, credit, active)
                        },
                        probability: e.probability,
                        seconds: (hold(s) * UNIT) as f64 / 3e6,
                        rewards: [
                            f64::from(age == 0),
                            e.rewards[1],
                            save(s, m) as f64 / 1e6,
                            passed.saturating_sub(3 * deadline) as f64 / 3e6,
                            e.rewards[1] * f64::from(active) * (end.min(4) - age.min(4)) as f64,
                        ],
                    })
                    .collect()
            })
            .unwrap();
            let [starts, damage, reduction, excess, bonus_rate] = reference.rates;
            close(b.seconds, 1. / starts);
            close(b.rates.per_second[0], starts);
            close(b.rates.per_second[1], damage);
            close(b.clock.reduction, reduction);
            close(b.clock.excess, excess);
            close(bonus, bonus_rate);
        }
    }
}

#[test]
fn delayed_credit_rejects_invalid_lattices_and_overflow() {
    use crate::markov::cycle::accelerated_delayed;
    let run = |unit, divisor, delay, deadline, saved| {
        accelerated_delayed(
            &[false],
            &[band(0, 3)],
            unit,
            divisor,
            delay,
            deadline,
            |s, _| Ok::<_, Error>((deterministic(s, !s), saved)),
        )
    };
    for bad in [
        run(0, 0, 3, UNIT, 0),
        run(UNIT, 0, 3, UNIT, 0),
        run(UNIT, 3, 0, UNIT, 0),
        run(UNIT, 3, 257, UNIT, 0),
        run(UNIT, 3, 2, UNIT, 0),
        run(UNIT, 3, 3, u64::MAX, 0),
        run(UNIT, 3, 3, UNIT, u64::MAX),
        run(UNIT, 3, 3, UNIT, u64::MAX / 3),
    ] {
        assert!(matches!(bad, Err(Error::InvalidLaw)));
    }
}
