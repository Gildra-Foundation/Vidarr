use super::*;
use crate::{
    armor::Armor,
    fury::{
        rotation::{Resolution, Weapon},
        Fury,
    },
};

pub(super) fn models(builds: &[&[u32]]) -> Vec<Horizon> {
    variants(builds, None)
}

fn variants(variants: &[&[u32]], pull: Option<Pull>) -> Vec<Horizon> {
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
                weapon_bins: if pull.is_some() { 1 } else { 24 },
            },
        })
        .collect();
    match pull {
        Some(p) => Horizon::prepare_pull(&inputs, p, 2),
        None => Horizon::prepare_many(&inputs, 2),
    }
    .unwrap()
}

#[test]
fn charge_precedes_recklessness_and_only_deferred_swings_get_the_buff() {
    let v: &[&[u32]] = &[&[112281, 119139, 112272, 112268]];
    let pull = Pull {
        charge: true,
        off_hand_us: 50_000,
    };
    let m = &variants(v, Some(pull))[0];
    let phases = &m.phases[0].phases;
    let plain = phases.at(m.base).0;
    let (active, _, _) = phases.during(m.base, 18_000_000);
    let offset = m.schedule.unwrap().after(0);
    let (_, off) = offset.terms(150_000, 1_000_000, |_| &active.autos).unwrap();
    let (_, natural) = offset.terms(150_000, 1_000_000, |_| &plain.autos).unwrap();
    assert_eq!(off[2].1, 1.);
    close(off[2].0.points(), 1.5 * natural[2].0.points());
    let base = &variants(
        v,
        Some(Pull {
            charge: false,
            ..pull
        }),
    )[0];
    for i in [0, 1] {
        assert_eq!(m.swings[i].1, base.swings[i].1);
        close(m.swings[i].0.points(), 20. + base.swings[i].0.points());
    }
    assert!(m.opening > base.opening);
    let mut c = m.initial(m.swings[0].0);
    let mut edges = vec![];
    let (r, last) = m
        .row(&mut c, m.clock(6_000_000).unwrap(), None, &mut edges)
        .unwrap();
    assert!(!last);
    close(r.casts, 1.);
    assert!(edges.iter().all(|e| e.next.weapon_phase == 0));
    // Independent terminal cuts just before and at the delayed swing.
    let before = m.exact(49_999, 4).unwrap().final_interval_damage;
    let through = m.exact(50_000, 4).unwrap().final_interval_damage;
    assert!(through > before);
    close(through, m.exact(50_001, 4).unwrap().final_interval_damage);
    assert_eq!(m.exact(50_000, 4).unwrap().reck_casts, 1.);
}

#[test]
fn wake_on_white_damage_never_interrupts_the_gcd() {
    let m = &variants(
        &[&[]],
        Some(Pull {
            charge: false,
            off_hand_us: 25_000,
        }),
    )[0];
    let mut waiting = m.initial(Rage::default());
    let mut acting = waiting;
    waiting.s.bt = 3000;
    waiting.s.debt = m.phases[0].phases.up.strikes.ready_debt + 3000;
    let mut edges = Vec::new();
    let clock = m.clock(10_000_000).unwrap();
    m.row(&mut waiting, clock, None, &mut edges).unwrap();
    assert_eq!(waiting.elapsed, m.unit);
    assert!(edges.iter().any(|e| e.next.rage.points() > 0.));
    assert!(edges.iter().any(|e| e.next.rage.points() == 0.));
    m.row(&mut acting, clock, None, &mut edges).unwrap();
    assert_eq!(acting.elapsed, 3 * m.unit);
}

#[test]
fn distinct_pulls_never_share_their_opening_or_weapon_phase() {
    let mut inputs = Vec::new();
    for (charge, off_hand_us) in [(false, 0), (true, 0), (true, 50_000), (true, 900_000)] {
        inputs.extend(variants(
            &[&[112281, 119139, 112268]],
            Some(Pull {
                charge,
                off_hand_us,
            }),
        ));
    }
    let us = 5_100_000;
    let serial = Horizon::compare(&inputs, us, 346197, 512, 1).unwrap();
    assert_eq!(
        serial,
        Horizon::compare(&inputs, us, 346197, 512, 4).unwrap()
    );
    for (i, (m, row)) in inputs.iter().zip(serial.0).enumerate() {
        let exact = m.exact(us, 100_000).unwrap();
        assert!((exact.dps - row.dps).abs() < 5. * row.standard_error + 1e-8);
        let alone = Horizon::compare(&inputs[i..=i], us, 346197, 512, 1).unwrap();
        assert_eq!(row, alone.0[0]);
    }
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

#[test]
fn the_delay_is_one_conditional_input_for_the_whole_horizon() {
    let v: &[&[u32]] = &[&[112281, 119139, 112272, 112268]];
    let mut m = variants(
        v,
        Some(Pull {
            charge: true,
            off_hand_us: 10_000,
        }),
    );
    let delay = Delay::charge(m[0].schedule.unwrap()).unwrap();
    // Independent standard normal CDF. P(floor(D) < 50) =
    // (Phi(0) - Phi(-1.6))/(1 - Phi(-1.6)).
    let p = 0.4710118225587811;
    close(delay.offsets().map(|(_, x)| x).sum(), 1.);
    close(
        delay.offsets().map(|(ms, x)| ms as f64 * x).sum(),
        52.434181664659924,
    );
    close(
        delay
            .offsets()
            .filter(|(ms, _)| *ms < 50)
            .map(|(_, x)| x)
            .sum(),
        p,
    );
    assert_eq!(delay.offset(1. - p - 1e-10), 50);
    assert_eq!(delay.offset(1. - p + 1e-10), 49);
    assert_eq!(delay.offset(1.0_f64.next_down()), 10);
    // Compare the exact mixture with the two possibilities at 49.999 ms.
    // No stack grant, expiry or change of Enrage can intervene at 10–49 ms.
    let us = 49_999;
    let early = m[0].exact(us, 4).unwrap().dps;
    let late = variants(
        v,
        Some(Pull {
            charge: true,
            off_hand_us: 50_000,
        }),
    )[0]
    .exact(us, 4)
    .unwrap()
    .dps;
    assert!(early > late);
    m[0].delay = Some(delay);
    let exact = m[0].exact(us, 5000).unwrap();
    close(exact.dps, early * p + late * (1. - p));
    assert_eq!(
        m[0].exact(us, exact.work as usize - 1),
        Err(Failure::Chain(markov::Error::TooManyStates))
    );
    let serial = Horizon::compare(&m, us, 715839, 4096, 1).unwrap();
    assert_eq!(serial, Horizon::compare(&m, us, 715839, 4096, 4).unwrap());
    assert!(serial.0[0].standard_error > 0.);
    assert!((serial.0[0].dps - exact.dps).abs() < 5. * serial.0[0].standard_error);
}

#[test]
fn a_noisy_pair_gets_two_new_means_and_cannot_exceed_its_ceiling() {
    use super::super::{Precision, Stream};
    let m = variants(
        &[&[], &[112301], &[136069], &[112268]],
        Some(Pull::default()),
    );
    let us = 7_000_000;
    // With only two pilot groups, a low-rate proc can be completely
    // absent. An artificially strict target exercises the hard ceiling.
    let plan = Precision {
        target_se_pp: 0.0001,
        min_batches: 32,
        max_batches: 64,
    };
    let seed = 375;
    let pilot = 2;
    let initial = Horizon::compare_adaptive(&m, us, seed, pilot, plan, 2).unwrap();
    let result = Horizon::compare_checked(&m, us, seed, pilot, plan, 0.0002, 3).unwrap();
    let retry = Stream::following_seed(seed, pilot + plan.max_batches, plan.max_batches).unwrap();
    assert!(
        result.seeds.contains(&retry),
        "{:?} {:?}",
        initial.pilot_gains,
        initial.gains
    );
    assert!(!result.met);
    assert_eq!(initial.estimates[0], result.estimates[0]);
    for (i, &s) in result.seeds.iter().enumerate().skip(1) {
        if initial.counts[i] == plan.max_batches || initial.gains[i - 1].standard_error_pp <= 0.0002
        {
            assert_eq!(s, initial.seed);
            assert_eq!(result.gains[i - 1], initial.gains[i - 1]);
        } else {
            assert_eq!(s, retry);
            assert_eq!(result.counts[i], plan.max_batches);
        }
        let (rows, gains) = Horizon::compare(&m, us, s, result.counts[i], 1).unwrap();
        assert_eq!(result.references[i - 1], rows[0].dps);
        assert_eq!(result.estimates[i], rows[i]);
        assert_eq!(result.gains[i - 1], gains[i - 1]);
    }
    assert!(Horizon::compare_checked(&m, us, seed, pilot, plan, f64::NAN, 1).is_err());
    assert!(Horizon::compare_checked(&m, us, seed, pilot, plan, 0., 1).is_err());
}

#[test]
fn verify_uses_disjoint_groups_and_keeps_reference_and_tied_outsiders() {
    let ms = models(&[&[], &[], &[136069], &[136069]]);
    let us = 25_000_000;
    let screen = || Horizon::screen(&ms, us, 777, 64, 3, 1, 0.).unwrap();
    let initial = screen();
    assert_eq!(
        initial
            .ranking()
            .iter()
            .filter(|r| r.standing.contender)
            .map(|r| r.standing.index)
            .collect::<Vec<_>>(),
        [2, 3]
    );
    assert!(screen().verify(64, 2).is_err());
    let rows = initial.verify(128, 1).unwrap();
    assert_eq!(rows, screen().verify(128, 4).unwrap());
    assert_eq!(
        rows.iter().map(|r| r.standing.index).collect::<Vec<_>>(),
        [0, 2, 3]
    );
    let seed = super::super::Stream::following_seed(777, 64, 128).unwrap();
    let exact = Horizon::compare(&ms, us, seed, 128, 2).unwrap().0;
    for r in rows {
        assert_eq!((r.seed, r.groups), (seed, 128));
        assert_eq!(r.forecast, exact[r.standing.index]);
        assert_eq!(r.standing.contender, r.standing.index > 0);
    }
    assert!(Horizon::screen(&[], us, 1, 2, 1, 5, 2.).is_err());
}

#[test]
fn further_confirmation_preserves_the_base_and_reserves_all_earlier_groups() {
    let ms = models(&[&[], &[], &[136069], &[136069]]);
    let us = 25_000_000;
    let round = |workers| {
        Horizon::screen(&ms, us, 777, 64, workers, 4, 0.)
            .unwrap()
            .confirm(128, workers)
            .unwrap()
    };
    let first = round(1);
    assert_eq!(first.ranking().len(), 4);
    assert!(round(1).confirm(128, 1).is_err());
    let last = first.confirm(256, 1).unwrap();
    assert_eq!(last.ranking(), round(4).confirm(256, 4).unwrap().ranking());
    let seed = super::super::Stream::following_seed(777, 64 + 128, 256).unwrap();
    let control = Horizon::compare(&ms, us, seed, 256, 2).unwrap().0;
    assert_eq!(
        last.ranking()
            .iter()
            .map(|r| r.standing.index)
            .collect::<Vec<_>>(),
        [0, 2, 3]
    );
    for row in last.ranking() {
        assert_eq!((row.groups, row.seed), (256, seed));
        assert_eq!(row.forecast, control[row.standing.index]);
    }
}

#[test]
fn bloodcraze_increases_only_direct_blood_damage_across_thane_cooldowns() {
    let v = variants(
        &[
            &[112281, 119139, 112301, 117404, 136454, 136447],
            &[112281, 119139, 112301, 117404, 136454, 136447, 112274],
        ],
        Some(Pull {
            charge: true,
            off_hand_us: 50_000,
        }),
    );
    assert!(v[0].share(&v[1]).is_none());
    let (forecasts, g) = Horizon::compare(&v, 62_000_000, 510071, 128, 2).unwrap();
    let (plain, buffed) = (forecasts[0], forecasts[1]);
    assert!(g[0].percent > 0.);
    assert_eq!(plain.bloodbath_dot_dps, buffed.bloodbath_dot_dps);
    assert_eq!(plain.lightning_dps, buffed.lightning_dps);
    assert_eq!(plain.rampage_casts, buffed.rampage_casts);
    assert_eq!(plain.decisions, buffed.decisions);
    assert!(plain.bloodbath_dot_dps > 0. && plain.lightning_dps > 0.);
}

#[test]
fn no_storm_bolt_or_flashing_skies_without_thane_actions_on_the_list() {
    let v = variants(
        &[
            &[112281, 119139, 112301, 117404],
            &[112281, 119139, 112301, 117404, 112284, 112198, 118850],
            &[112281, 119139, 112301, 117404, 117394],
        ],
        Some(Pull {
            charge: true,
            off_hand_us: 50_000,
        }),
    );
    let run = |m: &Horizon| {
        Horizon::compare(std::slice::from_ref(m), 45_000_000, 510071, 128, 2)
            .unwrap()
            .0[0]
    };
    let base = run(&v[0]);
    assert!(base.lightning_dps > 0.);
    assert_eq!(base.bladestorm_dps, 0.);
    for m in &v[1..] {
        assert_eq!(base, run(m));
    }
}
