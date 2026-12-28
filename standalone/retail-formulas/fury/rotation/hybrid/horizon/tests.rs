use super::*;
use crate::{
    armor::Armor,
    fury::{
        rotation::{Resolution, Weapon},
        Fury,
    },
};

fn models(variants: &[&[u32]]) -> Vec<Horizon> {
    let weapon = Weapon {
        min: 300.,
        max: 420.,
        speed: 3.6,
        dps: 100.,
    };
    let builds: Vec<_> = variants
        .iter()
        .map(|extra| {
            let talents: Vec<_> = [112261, 112265, 112277, 117400, 117402]
                .into_iter()
                .chain(extra.iter().copied())
                .map(|id| (id, 1))
                .collect();
            Fury::new(&talents).unwrap()
        })
        .collect();
    let inputs: Vec<_> = builds
        .iter()
        .map(|build| Candidate {
            build,
            race: "pandaren",
            items: &[],
            full_plate: false,
            weapons: [&weapon; 2],
            target: Armor::RAID_90.into(),
            resolution: Resolution {
                rage: Grid::Exact,
                weapon_bins: 24,
            },
        })
        .collect();
    Horizon::prepare_many(&inputs, 2).unwrap()
}

fn close(a: f64, b: f64) {
    assert!((a - b).abs() <= 1e-9 * b.abs().max(1.), "{a} vs {b}");
}

#[test]
fn first_interval_contains_one_white_pair_and_exactly_one_instant_cast() {
    let m = &models(&[&[112268]])[0];
    let model = m.phases[0].phases.at(State::default()).0;
    let t = &model.strikes;
    let expected = t.bt_hit[0] * (1. + t.bt_crit * (t.bt_critical_factor - 1.)) * model.physical;
    let horizon = m.exact(t.gcd_us, 4).unwrap();
    close(horizon.final_interval_damage, expected);
    close(horizon.dps * t.gcd_us as f64 / 1e6, expected + m.opening);
    close(horizon.decisions, 1.);
    let later = m.exact(t.gcd_us + 1, 200).unwrap();
    close(later.decisions, 2.);
    assert!(later.dps > horizon.dps);
    assert_eq!(
        m.exact(t.gcd_us, 1),
        Err(Failure::Chain(markov::Error::TooManyStates))
    );
}

#[test]
fn idle_rechecks_manual_activation_and_clips_its_last_second() {
    let m = &models(&[&[112281, 119139, 136735]])[0];
    let mut c = m.initial(Rage::default());
    c.cooldown = m.unit;
    c.s.bt = 3000;
    c.s.debt = m.phases[0].phases.up.strikes.ready_debt + 3000;
    c.s.odyn = 120_000_000;
    let mut edges = Vec::new();
    let (a, done) = m
        .row(&mut c, m.clock(30_000_000).unwrap(), Some(0.5), &mut edges)
        .unwrap();
    assert!(!done);
    assert_eq!(a.casts, 0.);
    assert_eq!(c.elapsed, m.unit);
    assert_eq!(c.cooldown, 0);
    // Opening Recklessness grants rage at this very decision.
    let (b, done) = m
        .row(&mut c, m.clock(1_000_000).unwrap(), Some(0.5), &mut edges)
        .unwrap();
    assert!(done);
    assert_eq!(b.casts, 1.);
    close(b.reck_time, 0.5);
    assert!(edges.is_empty());
}

#[test]
fn crossing_35_keeps_execute_cooldown_and_the_pending_odyn_tick() {
    let m = &models(&[&[112279, 136735, 136451, 112301]])[0];
    assert_eq!(m.map, [0, 1, 1, 1]);
    let clock = m.clock(10_000_000).unwrap();
    let mut before = m.initial(Rage::from_points(40.).unwrap());
    before.elapsed = 18_000_000;
    before.s.debt = m.phases[0].phases.up.strikes.ready_debt + 3000;
    before.s.bt = 3000;
    before.s.odyn = 135_000_000;
    let mut edges = Vec::new();
    let (first, done) = m.row(&mut before, clock, Some(0.3), &mut edges).unwrap();
    assert!(!done);
    assert_eq!(before.elapsed, 19_500_000);
    assert_eq!(first.executes, 0.);
    assert_eq!(first.odyn, 0.);
    let mut locked = before;
    locked.s.execute = 1000;
    let (a, _) = m.row(&mut before, clock, Some(0.3), &mut edges).unwrap();
    let (b, _) = m.row(&mut locked, clock, Some(0.3), &mut edges).unwrap();
    assert_eq!(a.executes, 1.);
    assert_eq!(b.executes, 0.);
    assert!(a.odyn > 0. && b.odyn > 0.);
    assert!(a.wounds > 0. && b.wounds == 0.);
}

#[test]
fn finite_rows_match_the_exact_law_and_worker_order() {
    let m = models(&[&[112268, 112281, 119139, 112301], &[112281, 119139, 112301]]);
    let us = 4_900_000;
    let first = Horizon::compare(&m, us, 4387, 256, 1).unwrap();
    assert_eq!(first, Horizon::compare(&m, us, 4387, 256, 4).unwrap());
    for (model, row) in m.iter().zip(&first.0) {
        let exact = model.exact(us, 100_000).unwrap();
        assert!((row.dps - exact.dps).abs() <= 5. * row.standard_error + 1e-7);
        close(row.reck_seconds, 4.9);
        close(row.reck_casts, 1.);
        assert!(row.bloodbath_dot_dps > 0.);
    }
    assert!(Horizon::compare(&m, us, 1, 1, 2).is_err());
    assert!(Horizon::compare(&m, us, 1, 2, 0).is_err());
    assert!(m[0].exact(0, 100).is_err());
}

#[test]
fn sharing_bolts_preserves_final_damage_and_non_lightning_rewards() {
    let m = models(&[&[], &[136069]]);
    let window = 23_000_000;
    let (rows, _) = Horizon::compare(&m, window, 737, 64, 3).unwrap();
    let (alone, _) = Horizon::compare(&m[1..], window, 737, 64, 1).unwrap();
    assert!(rows[1].lightning_dps > rows[0].lightning_dps);
    close(rows[1].dps, alone[0].dps);
    close(
        rows[1].final_interval_damage,
        alone[0].final_interval_damage,
    );
    close(
        rows[1].dps - rows[0].dps,
        rows[1].lightning_dps - rows[0].lightning_dps,
    );
    assert_eq!(rows[0].execute_casts, rows[1].execute_casts);
    assert_eq!(rows[0].decisions, rows[1].decisions);
}

#[test]
fn unequal_confirmation_prefixes_match_separate_fixed_contrasts() {
    use super::super::Precision;
    let input = models(&[&[], &[136069], &[112268], &[112301], &[112279]]);
    let us = 35_000_000;
    let seed = 957441;
    let pilot = 32;
    let goal = Precision {
        target_se_pp: 0.35,
        min_batches: 8,
        max_batches: 127,
    };
    let r = Horizon::compare_adaptive(&input, us, seed, pilot, goal, 4).unwrap();
    let serial = Horizon::compare_adaptive(&input, us, seed, pilot, goal, 1).unwrap();
    assert_eq!(r.counts, serial.counts);
    assert_eq!(r.estimates, serial.estimates);
    assert_eq!(r.gains, serial.gains);
    assert_eq!(
        r.seed,
        super::super::Stream::following_seed(seed, pilot, goal.max_batches).unwrap()
    );
    assert_eq!(r.counts[0], *r.counts[1..].iter().max().unwrap());
    assert!(r.counts.iter().any(|&v| v < r.counts[0]));
    assert_eq!(
        r.met,
        r.gains
            .iter()
            .all(|g| g.standard_error_pp <= goal.target_se_pp)
    );
    for (i, &n) in r.counts.iter().enumerate().skip(1) {
        let (fixed, gains) = Horizon::compare(&input, us, r.seed, n, 2).unwrap();
        assert_eq!(fixed[i], r.estimates[i]);
        assert_eq!(fixed[0].dps, r.references[i - 1]);
        assert_eq!(gains[i - 1], r.gains[i - 1]);
    }
    assert!(Horizon::compare_adaptive(
        &input,
        us,
        seed,
        pilot,
        Precision {
            target_se_pp: 0.,
            ..goal
        },
        4
    )
    .is_err());
    assert!(Horizon::compare_adaptive(&input, us, seed, u32::MAX as usize, goal, 4).is_err());
}
