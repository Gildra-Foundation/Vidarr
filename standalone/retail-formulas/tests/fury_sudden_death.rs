use retail_formulas::{
    critical::CriticalDamage,
    fury::{
        execute::ExecuteState,
        priority::Action,
        sudden_death::{SuddenDeath, SuddenDeathState as State},
        Fury,
    },
    markov::{self, Outcome},
    Error,
};

fn fury() -> Fury {
    Fury::new(&[(112301, 1)]).unwrap()
}

fn law() -> SuddenDeath {
    let f = fury();
    let stats = f.precombat("dwarf", &[], false).unwrap();
    f.sudden_death(&stats).unwrap()
}

fn close(x: f64, y: f64) {
    assert!((x - y).abs() < 1e-12, "{x} vs {y}");
}

#[test]
fn live_aura_and_faster_of_attack_or_spell_haste() {
    let d = law();
    assert_eq!(d.rppm, 1.7);
    assert_eq!((d.icd_ms, d.duration_ms, d.max_stacks), (3000, 12000, 2));
    for (a, s) in [(0.8, 1.), (1., 0.8)] {
        close(fury().sudden_death_with_haste(a, s).unwrap().rppm, 2.125);
    }
    for entries in [vec![], vec![(112301, 1), (117385, 1)]] {
        let f = Fury::new(&entries).unwrap();
        assert_eq!(f.sudden_death_with_haste(1., 1.).unwrap_err(), Error::Entry);
    }
    assert!(fury().sudden_death_with_haste(1., f64::NAN).is_err());
}

#[test]
fn eligibility_counts_foreground_specials_once_and_obeys_the_icd_boundary() {
    let d = law();
    let first = d
        .outcomes(State::default(), Some(Action::Bloodthirst), 1500)
        .unwrap();
    assert!(!first[0].attempt);
    assert_eq!(first[0].next.since_attempt_ms, 1500);
    let locked = State {
        since_attempt_ms: 2999,
        icd_ms: 1,
        ..State::default()
    };
    let [blocked, _] = d.outcomes(locked, Some(Action::RagingBlow), 1).unwrap();
    assert!(!blocked.attempt);
    assert_eq!(blocked.next.since_attempt_ms, 3000);
    assert_eq!(blocked.next.blp_ms, 0);
    for action in [
        Action::Rampage,
        Action::RagingBlow,
        Action::Bloodthirst,
        Action::Execute,
        Action::Whirlwind,
        Action::Bloodbath,
        Action::CrushingBlow,
        Action::ThunderClap,
        Action::ThunderBlast,
        Action::StormBolt,
        Action::OdynsFury,
        Action::Bladestorm,
    ] {
        let [miss, hit] = d.outcomes(blocked.next, Some(action), 0).unwrap();
        assert!(hit.attempt && hit.proc && miss.attempt && !miss.proc);
        close(hit.probability, 0.085);
        assert_eq!(miss.next.blp_ms, 3000);
        assert_eq!(miss.next.since_attempt_ms, 0);
        assert_eq!(hit.next.icd_ms, 3000);
        assert!(!d.outcomes(miss.next, Some(action), 0).unwrap()[0].attempt);
    }
    for action in [None, Some(Action::Avatar), Some(Action::Recklessness)] {
        let [no, yes] = d.outcomes(blocked.next, action, 2500).unwrap();
        assert!(!no.attempt && !yes.attempt);
        assert_eq!(yes.probability, 0.);
        assert_eq!(no.next.since_attempt_ms, 3500);
        assert_eq!(no.next.blp_ms, 0);
    }
}

#[test]
fn protection_includes_the_current_gap_and_resets_only_on_success() {
    let d = law();
    let s = State {
        since_attempt_ms: 1500,
        blp_ms: 52000,
        ..State::default()
    };
    let [fail, hit] = d.outcomes(s, Some(Action::Whirlwind), 1200).unwrap();
    // At 52 s the bonus has not started yet. At 53.5 s it is 4.75%.
    close(hit.probability, 0.0425 * 1.0475);
    close(hit.probability + fail.probability, 1.);
    assert_eq!(fail.next.blp_ms, 53500);
    assert_eq!(hit.next.blp_ms, 0);
    assert_eq!(hit.next.icd_ms, 1800);
    assert_eq!(hit.next.since_attempt_ms, 1200);
    let old = State {
        blp_ms: 999_999,
        since_attempt_ms: 3500,
        ..s
    };
    let [fail, hit] = d.outcomes(old, Some(Action::Bloodthirst), 0).unwrap();
    assert_eq!(fail.next.blp_ms, 1_000_000);
    assert_eq!((fail.probability, hit.probability), (0., 1.));
}

#[test]
fn both_stacks_refresh_together_and_execute_consumes_after_the_proc() {
    let f = fury();
    let stats = f.precombat("dwarf", &[], false).unwrap();
    let d = f.sudden_death(&stats).unwrap();
    for stacks in 0..=2 {
        let s = State {
            stacks,
            remaining_ms: if stacks == 0 { 0 } else { 2000 },
            since_attempt_ms: 1500,
            ..State::default()
        };
        let [fail, hit] = d.outcomes(s, Some(Action::Rampage), 2000).unwrap();
        assert_eq!(fail.next.stacks, 0);
        assert_eq!(hit.next.stacks, (stacks + 1).min(2));
        assert_eq!(hit.next.remaining_ms, 10_000);
        for out in d.outcomes(s, Some(Action::Execute), 500).unwrap() {
            let cast = f
                .execute(
                    &stats,
                    [100., 90.],
                    CriticalDamage::default(),
                    ExecuteState {
                        sudden_death: stacks,
                        sudden_death_proc: out.proc,
                        ..ExecuteState::default()
                    },
                )
                .unwrap();
            assert_eq!(cast.target_ready(90.), stacks > 0);
            assert_eq!(cast.resets_cooldown, out.proc);
            assert_eq!(cast.consumes_sudden_death, out.consumed);
            assert_eq!(cast.sudden_death_remaining, out.next.stacks);
            let lifetime = if out.next.stacks == 0 {
                0
            } else if out.proc {
                11500
            } else {
                1500
            };
            assert_eq!(out.next.remaining_ms, lifetime);
        }
    }
}

#[test]
fn stationary_opportunities_match_the_closed_renewal_sum() {
    // Homogeneous opportunities every 1.5 s without consumption. Let N be
    // the inter-proc gap in these units. The ICD blocks the first point,
    // the second covers 3 s, later checks 1.5 s. P(N>213) is zero.
    let survival = |n: i32| -> f64 {
        (2..=n)
            .map(|k| {
                let p = if k == 2 { 0.085 } else { 0.0425 };
                let protection = (0.1275 * f64::from(k) - 3.5).max(1.);
                (1. - p * protection).max(0.)
            })
            .product()
    };
    assert_eq!(survival(213), 0.);
    let mean: f64 = (0..213).map(survival).sum();
    let covered: f64 = (0..8).map(survival).sum();
    let d = law();
    let balance = markov::stationary(State::default(), |s| {
        d.outcomes(s, Some(Action::Whirlwind), 1500)
            .unwrap()
            .into_iter()
            .map(|o| Outcome {
                probability: o.probability,
                seconds: 1.5,
                next: o.next,
                rewards: [
                    f64::from(o.proc),
                    f64::from(o.attempt),
                    1.5 * f64::from(s.stacks > 0 || o.proc),
                ],
            })
            .collect()
    })
    .unwrap();
    close(balance.rates[0], 1. / (mean * 1.5));
    close(balance.rates[1], (mean - 1.) / (mean * 1.5));
    close(balance.rates[2], covered / mean);
}
