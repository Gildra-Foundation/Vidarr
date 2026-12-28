//! Separate the two Avatar sources by recovering eligible Lightning Strikes
//! from the ordinary and guaranteed bolt counts in the full rotation.
use retail_formulas::{
    armor::Armor,
    fury::{
        analytical::Failure,
        equipped::ItemStats,
        priority::Branch,
        rotation::{
            hybrid::{Budget, Precision, Storm},
            Grid, RotationRates, Target,
        },
        Fury,
    },
    stock::Weapon,
};

const REQUIRED: [u32; 4] = [112285, 117400, 112205, 117382];

fn solve(talents: &[u32]) -> Result<RotationRates, Failure> {
    solve_phase(talents, 100.)
}

fn setup(talents: &[u32], health_pct: f64) -> Result<(Fury, ItemStats, Weapon, Target), Failure> {
    let mut entries = vec![(112261, 1), (112265, 1), (112277, 1)];
    entries.extend(talents.iter().map(|&id| (id, 1)));
    let item = ItemStats {
        strength: 1300.,
        ..Default::default()
    };
    let weapon = Weapon {
        min: 300.,
        max: 420.,
        speed: 3.6,
        dps: 100.,
    };
    Ok((
        Fury::new(&entries)?,
        item,
        weapon,
        Target {
            armor: Armor::RAID_90,
            health_pct,
        },
    ))
}

fn solve_phase(talents: &[u32], health_pct: f64) -> Result<RotationRates, Failure> {
    let (build, item, weapon, target) = setup(talents, health_pct)?;
    build.rotation(
        Branch::Thane,
        "pandaren",
        &[item],
        false,
        [&weapon; 2],
        target,
        Grid::Five,
    )
}

fn sampled(talents: &[u32], health_pct: f64) -> Result<Storm, Failure> {
    let (build, item, weapon, target) = setup(talents, health_pct)?;
    build.prepare_hybrid_storm("pandaren", &[item], false, [&weapon; 2], target, Grid::Five)
}

#[test]
fn noisy_phase_uses_fresh_batches_and_exposes_a_missed_target() {
    let a = [117400, 117402, 117404];
    let b = [117400, 117402, 117404, 136451];
    let models = [
        sampled(&a, 15.).unwrap(),
        sampled(&a, 15.).unwrap(),
        sampled(&b, 15.).unwrap(),
    ];
    let pilot = Budget {
        seed: 8771,
        batches: 4,
        warmup: 1,
        cycles: 1,
    };
    let goal = Precision {
        target_se_pp: 1e-10,
        min_batches: 2,
        max_batches: 6,
    };
    let r = Storm::compare_adaptive(&models, pilot, goal, 3).unwrap();
    assert_eq!(r.pilot_gains, Storm::compare(&models, pilot, 1).unwrap().1);
    assert_eq!(r.pilot_gains[0].percent, 0.);
    assert_eq!(r.confirmation.batches, goal.max_batches);
    assert_ne!(r.confirmation.seed, pilot.seed);
    assert!(!r.met);
    let single = Storm::compare_adaptive(&models, pilot, goal, 1).unwrap();
    assert_eq!(single.gains, r.gains);
    assert_eq!(single.estimates, r.estimates);
    assert_eq!(
        Storm::compare(&models, r.confirmation, 1).unwrap(),
        (r.estimates, r.gains)
    );
    let idle = Storm::compare_adaptive(&models[..2], pilot, goal, 2).unwrap();
    assert!(idle.met);
    assert_eq!(idle.confirmation.batches, goal.min_batches);
    for invalid in [
        Precision {
            target_se_pp: f64::NAN,
            ..goal
        },
        Precision {
            target_se_pp: 0.,
            ..goal
        },
        Precision {
            min_batches: 1,
            ..goal
        },
        Precision {
            max_batches: 1,
            ..goal
        },
        Precision {
            max_batches: u32::MAX as usize,
            ..goal
        },
    ] {
        assert!(Storm::compare_adaptive(&models, pilot, invalid, 1).is_err());
    }
}

#[test]
fn the_clock_crosses_the_warmup_cut_and_changes_only_tick_damage_for_bloodborne() {
    let builds = [
        vec![117400, 117402, 117404],
        vec![117400, 117402, 117404, 136451],
        vec![117400, 117402, 117404, 136451, 112270],
    ];
    let budget = Budget {
        seed: 3939,
        batches: 4,
        warmup: 1,
        cycles: 2,
    };
    let models = builds.each_ref().map(|ids| sampled(ids, 15.).unwrap());
    let (rows, gains) = Storm::compare(&models, budget, 3).unwrap();
    let (plain, r, buff) = (rows[0], rows[1], rows[2]);
    assert_eq!(plain.wounds_dps, 0.);
    assert!(r.wounds_uptime > 0. && r.wounds_uptime <= 1.);
    assert!(r.wounds_dps > 0. && buff.wounds_dps > r.wounds_dps);
    assert_ne!(r.wounds_carry_per_second, 0.);
    close(
        r.wounds_effective_ticks_per_second + r.wounds_carry_per_second,
        6. * r.execute_per_second,
    );
    close(r.dps - r.wounds_dps, buff.dps - buff.wounds_dps);
    assert_eq!(r.wounds_ticks_per_second, buff.wounds_ticks_per_second);
    assert_eq!(r.wounds_carry_per_second, buff.wounds_carry_per_second);
    close(gains[0].percent, 100. * (r.dps / plain.dps - 1.));
    let idle = builds[..2]
        .iter()
        .map(|ids| sampled(ids, 100.).unwrap())
        .collect::<Vec<_>>();
    let (_, gain) = Storm::compare(&idle, budget, 2).unwrap();
    assert_eq!(gain[0].percent, 0.);
    assert!(gain[0].standard_error_pp < 1e-10);
}

#[test]
#[cfg_attr(debug_assertions, ignore = "paired hybrid and rolling product")]
fn joint_hybrid_estimates_match_the_half_second_lattice() {
    let ids = [117400, 117402, 117404, 136451];
    let full = solve_phase(&ids, 15.).unwrap();
    let sample = sampled(&ids, 15.)
        .unwrap()
        .estimate(
            Budget {
                seed: 430071,
                batches: 64,
                warmup: 4,
                cycles: 64,
            },
            4,
        )
        .unwrap();
    // A very rare Rampage (about one per 470 seconds) has much
    // higher relative sampling noise than the total DPS.
    for (a, b, se) in [
        (sample.dps, full.dps, sample.standard_error),
        (
            sample.wounds_dps,
            full.wounds_dps,
            sample.wounds_standard_error,
        ),
        (
            sample.execute_per_second,
            full.execute_per_second,
            sample.execute_standard_error,
        ),
        (
            sample.raging_blow_per_second,
            full.raging_blow_per_second,
            sample.raging_blow_standard_error,
        ),
        (
            sample.rampage_per_second,
            full.rampage_per_second,
            sample.rampage_standard_error,
        ),
    ] {
        assert!((a - b).abs() < 5. * se, "{a} vs {b}, se {se}");
    }
    assert!((sample.dps / full.dps - 1.).abs() < 0.01);
    assert!((sample.wounds_dps / full.wounds_dps - 1.).abs() < 0.01);
    assert!((sample.wounds_ticks_per_second / full.wounds_ticks_per_second - 1.).abs() < 0.01);
}

#[test]
fn manual_storm_rejects_an_incomplete_thunder_package() {
    for missing in REQUIRED {
        let mut ids = REQUIRED.to_vec();
        ids.retain(|&id| id != missing);
        ids.push(117402);
        for _ in 0..2 {
            assert_eq!(
                solve(&ids).unwrap_err(),
                Failure::UnsupportedTalent(117402),
                "missing {missing}"
            );
            ids.reverse();
        }
    }
}

#[test]
fn background_storm_shares_parent_bolts_with_power_and_has_no_manual_grants() {
    let ids = [117400, 117402, 117404];
    let r = solve(&ids).unwrap();
    let parents = r.raging_blow_per_second + r.execute_per_second;
    // 25% outside, 32.5% inside. Only the former bolts may start Avatar.
    let active = (r.lightning_per_second - 0.25 * parents) / 0.075;
    assert!(active > 0. && active < parents);
    close(r.avatar_procs_per_second, 0.025 * (parents - active));
    close(r.power.procs_per_second, 0.15 * r.lightning_per_second);
    close(r.avatar_uptime, 4. * r.avatar_procs_per_second);
    assert_eq!(r.avatar_per_second, 0.);
    assert_eq!(r.blast_granted_per_second, 0.);
    assert_eq!(r.avatar_extensions_per_second, 0.);
    assert_eq!(r.clap_per_second, 0.);
    let neutral = solve(&[117400, 117402, 117404, 136068, 136070]).unwrap();
    assert_eq!(neutral.dps, r.dps);
    assert_eq!(neutral.avatar_uptime, r.avatar_uptime);
    assert_eq!(neutral.power, r.power);
    let dormant = solve(&[117400, 117402, 117404, 136451]).unwrap();
    assert_eq!(dormant.dps, r.dps);
    assert_eq!(dormant.wounds_dps, 0.);
    assert_eq!(
        solve(&[117400, 117402, 112271]).unwrap_err(),
        Failure::UnsupportedTalent(112271)
    );
}

#[test]
fn anger_management_requires_a_manual_recklessness_and_background_avatar() {
    for ids in [
        &[117400, 117402, 134032][..],
        &[117400, 117402, 112285, 112205, 117382, 134032],
        &[117400, 117402, 112281, 112285, 112205, 117382, 134032],
    ] {
        assert!(matches!(
            sampled(ids, 15.),
            Err(Failure::UnsupportedTalent(134032))
        ));
        assert_eq!(solve(ids).unwrap_err(), Failure::UnsupportedTalent(134032));
    }
}

#[test]
fn berserk_grants_and_bleeds_balance_with_and_without_anger_management() {
    let ids = [
        117400, 117402, 117404, 112281, 119139, 112301, 136451, 112270,
    ];
    let (_, item, weapon, target) = setup(&ids, 15.).unwrap();
    let mut models = Vec::new();
    for anger in [false, true] {
        let mut entries = vec![(112261, 1), (112265, 1), (112277, 1)];
        entries.extend(ids.iter().map(|&id| (id, 1)));
        if anger {
            entries.push((134032, 1));
        }
        for rank in 0..=4 {
            match rank {
                1 => entries.push((137004, 1)),
                2 => entries.push((137003, 1)),
                3 => entries.last_mut().unwrap().1 = 2,
                4 => entries.push((137002, 1)),
                _ => (),
            }
            models.push(
                Fury::new(&entries)
                    .unwrap()
                    .prepare_hybrid_storm(
                        "pandaren",
                        &[item],
                        false,
                        [&weapon; 2],
                        target,
                        retail_formulas::fury::rotation::Resolution {
                            rage: Grid::Exact,
                            weapon_bins: 24,
                        },
                    )
                    .unwrap(),
            );
        }
    }
    let budget = Budget {
        seed: 48131,
        batches: 4,
        warmup: 2,
        cycles: 6,
    };
    let rows = Storm::estimate_many(&models, budget, 1).unwrap();
    assert_eq!(rows, Storm::estimate_many(&models, budget, 4).unwrap());
    for (group, variants) in rows.chunks_exact(5).enumerate() {
        let base = &variants[0];
        let first = &variants[1];
        // Point one changes damage and stack history only.
        assert_eq!(first.spent, base.spent);
        assert_eq!(first.rampage_per_second, base.rampage_per_second);
        assert_eq!(first.lightning_per_second, base.lightning_per_second);
        assert!(first.dps > base.dps && first.lightning_dps > base.lightning_dps);
        assert!(first.bloodbath_dot_dps > base.bloodbath_dot_dps);
        assert!(first.wounds_dps > base.wounds_dps);
        for (rank, r) in variants.iter().enumerate() {
            let b = r.berserker;
            assert_eq!(r.anger_reduction_per_second > 0., group == 1);
            let duration = if rank == 4 { 18. } else { 12. };
            close(r.recklessness_uptime, duration * r.recklessness_per_second);
            close(
                b.mean_stacks + r.berserk_carry_per_second,
                8. * b.granted_per_second,
            );
            assert!(b.rampage_reck_per_second > 0.);
            assert!(b.uptime <= 1. && b.uptime <= b.mean_stacks);
            if rank == 4 {
                // A manual package can suppress the delayed grant from
                // Rampage on the same GCD.
                let extra = b.granted_per_second - r.rampage_per_second;
                assert!(extra >= 2. * r.recklessness_per_second - 1e-10);
                assert!(extra <= 3. * r.recklessness_per_second + 1e-10);
            } else if rank > 0 {
                close(b.granted_per_second, r.rampage_per_second);
            } else {
                close(b.granted_per_second + b.mean_stacks, 0.);
            }
            close(
                r.bloodbath_ticks_per_second + r.bloodbath_carry_per_second,
                2. * r.bloodbath_per_second,
            );
            close(
                r.wounds_effective_ticks_per_second + r.wounds_carry_per_second,
                6. * r.execute_per_second,
            );
        }
    }
}

#[test]
fn both_bleeds_and_sudden_death_survive_recklessness_renewals() {
    let ids = [
        117400, 117402, 117404, 112281, 119139, 112301, 136451, 112270,
    ];
    let mut accelerated = ids.to_vec();
    accelerated.push(134032);
    let models = [100., 15.]
        .map(|hp| sampled(&ids, hp).unwrap())
        .into_iter()
        .chain([100., 15.].map(|hp| sampled(&accelerated, hp).unwrap()))
        .collect::<Vec<_>>();
    let budget = Budget {
        seed: 44013,
        batches: 6,
        warmup: 2,
        cycles: 8,
    };
    let rows = Storm::estimate_many(&models, budget, 1).unwrap();
    assert_eq!(rows, Storm::estimate_many(&models, budget, 3).unwrap());
    for (index, r) in rows.into_iter().enumerate() {
        if index < 2 {
            assert!((90. ..93.).contains(&r.recklessness_per_second.recip()));
            assert_eq!(r.anger_reduction_per_second, 0.);
            assert_eq!(r.anger_excess_per_second, 0.);
        } else {
            assert!(r.recklessness_per_second > 1. / 90.);
            close(
                90. * r.recklessness_per_second,
                1. + r.anger_reduction_per_second - r.anger_excess_per_second,
            );
            close(r.anger_reduction_per_second, r.spent / 20.);
            assert!(r.anger_excess_per_second > 0.);
        }
        close(r.recklessness_uptime, 12. * r.recklessness_per_second);
        close(
            r.activation_rage_per_second,
            50. * r.recklessness_per_second,
        );
        assert!(
            r.activation_waste_per_second > 0.
                && r.activation_waste_per_second < r.activation_rage_per_second
        );
        assert!(r.overlap > 0. && r.overlap < r.avatar_uptime.min(r.recklessness_uptime));
        assert!(r.bloodbath_dps > 0. && r.crushing_blow_dps > 0.);
        assert!(r.bloodbath_dot_dps > 0. && r.wounds_dps > 0. && r.sudden_death_per_second > 0.);
        close(
            r.bloodbath_ticks_per_second + r.bloodbath_carry_per_second,
            2. * r.bloodbath_per_second,
        );
        close(
            r.wounds_effective_ticks_per_second + r.wounds_carry_per_second,
            6. * r.execute_per_second,
        );
    }
    for blocked in [137002, 137003, 112271, 136735] {
        let mut more = ids.to_vec();
        more.push(blocked);
        assert!(matches!(sampled(&more,15.),Err(Failure::UnsupportedTalent(id)) if id==blocked));
    }
}

#[test]
#[cfg_attr(
    debug_assertions,
    ignore = "Recklessness and background Avatar periodic product"
)]
fn recklessness_carries_avatar_power_and_bloodbath_across_modes() {
    for abandon in [false, true] {
        let mut ids = vec![117400, 117402, 117404, 112281];
        if abandon {
            ids.push(119139);
        }
        let r = solve(&ids).unwrap();
        assert!((90. ..93.).contains(&r.recklessness_per_second.recip()));
        close(r.recklessness_uptime, 12. * r.recklessness_per_second);
        close(r.avatar_uptime, 4. * r.avatar_procs_per_second);
        assert!(r.overlap > 0. && r.overlap < r.avatar_uptime.min(r.recklessness_uptime));
        close(r.generated + r.refunded, r.spent + r.wasted);
        close(
            r.activation_rage_per_second,
            if abandon {
                50. * r.recklessness_per_second
            } else {
                0.
            },
        );
        assert_eq!(r.activation_waste_per_second > 0., abandon);
        assert!(r.activation_waste_per_second <= r.activation_rage_per_second);
        assert_eq!(r.bloodbath_dot_dps > 0., abandon);
        assert_eq!(r.bloodbath_dps > 0., abandon);
        assert_eq!(r.crushing_blow_dps > 0., abandon);
        close(r.bloodbath_ticks_per_second, 2. * r.bloodbath_per_second);
        assert!(r.bloodthirst_per_second > 0. && r.raging_blow_per_second > 0.);
        assert!(r.power.consumed_per_second > 0.);
    }
}

#[test]
#[cfg_attr(debug_assertions, ignore = "joint rolling Wounds and Storm product")]
fn background_wounds_follow_execute_and_conserve_weight() {
    let ids = [117400, 117402, 117404];
    let base = solve_phase(&ids, 15.).unwrap();
    let mut build = ids.to_vec();
    build.push(136451);
    let r = solve_phase(&build, 15.).unwrap();
    assert!(r.wounds_dps > 0. && r.wounds_uptime > 0. && r.wounds_uptime <= 1.);
    assert!(r.avatar_uptime > 0. && r.power.procs_per_second > 0.);
    assert!((r.execute_per_second - base.execute_per_second).abs() > 1e-6);
    close(
        r.wounds_effective_ticks_per_second,
        6. * r.execute_per_second,
    );
    close(r.wounds_uptime, r.wounds_ticks_per_second);
    close(
        r.dps,
        r.weapon_dps
            + r.bloodthirst_dps
            + r.raging_blow_dps
            + r.rampage_dps
            + r.execute_dps
            + r.lightning_dps
            + r.wounds_dps,
    );
    close(r.generated + r.refunded, r.spent + r.wasted);
    assert!(r.residual < 1e-9);
    build.push(112270);
    let buff = solve_phase(&build, 15.).unwrap();
    assert!(buff.wounds_dps > r.wounds_dps && buff.wounds_dps <= 1.2 * r.wounds_dps + 1e-8);
    close(buff.dps - buff.wounds_dps, r.dps - r.wounds_dps);
    close(buff.wounds_ticks_per_second, r.wounds_ticks_per_second);
}

fn close(a: f64, b: f64) {
    assert!((a - b).abs() < 1e-8, "{a} vs {b}");
}

fn check(r: &RotationRates, talents: &[u32]) {
    let storm = talents.contains(&117402);
    let flashing = talents.contains(&117394);
    assert!(r.residual < 1e-10);
    assert!(0. < r.avatar_uptime && r.avatar_uptime < 1.);
    assert!(r.blast_per_second > 0. && r.clap_per_second > 0.);
    let manual = r.avatar_per_second;
    let period = 1. / manual;
    assert!(period >= 90. - 1e-8 && period < 93.);
    // 18428cd sc_warrior.cpp:4026–4045. One ordinary attempt per parent.
    // Flashing Skies also guarantees one bolt for every Thunder Blast.
    // Invert the two ordinary probabilities (0.25 inactive, 0.325 active)
    // separately for Blast and the other parents, without assuming that
    // the fraction of active casts equals the fraction of active time.
    let blast = r.blast_per_second;
    let other = r.clap_per_second + r.raging_blow_per_second;
    let active = |casts: f64, ordinary: f64| (ordinary - 0.25 * casts) / (0.325 - 0.25);
    let active_blast = active(
        blast,
        r.blast_lightning_per_second - f64::from(flashing) * blast,
    );
    let active_other = active(other, r.lightning_per_second - r.blast_lightning_per_second);
    assert!(0. < active_blast && active_blast < blast);
    assert!(0. < active_other && active_other < other);
    // Capacitance checks the aura before any scheduled Avatar is applied.
    let extensions = if talents.contains(&136068) {
        active_blast
    } else {
        0.
    };
    close(r.avatar_extensions_per_second, extensions);
    let inactive_blast = blast - active_blast;
    let eligible_bolts =
        (0.25 + f64::from(flashing)) * inactive_blast + 0.25 * (other - active_other);
    let procs = if storm { 0.10 * eligible_bolts } else { 0. };
    close(r.avatar_procs_per_second, procs);
    if storm && flashing {
        // sc_warrior.cpp:2386–2389 schedules both successes. Collapsing
        // the two checks into "at least one" loses this positive mass.
        let double = inactive_blast * 0.25 * 0.10 * 0.10;
        assert!(double > 1e-8);
        assert!(r.avatar_procs_per_second > procs - double);
    }
    // 437134 #3 adds four seconds per success, even for a double.
    // A hard cast adds 20 s to any outstanding background duration.
    close(r.avatar_uptime, 20. * manual + 4. * procs + 2. * extensions);

    // Only the manual cast grants two stacks and resets the six-second
    // shared cooldown (sc_warrior.cpp:1814–1835). Overflow counts as grants.
    let resets = if storm { manual } else { 0. };
    close(
        r.blast_granted_per_second,
        0.35 * r.bloodthirst_per_second + 2. * resets,
    );
    close(
        r.blast_granted_per_second,
        blast + r.blast_wasted_per_second + r.blast_expired_per_second,
    );
    assert!(blast + r.clap_per_second <= 1. / 6. + resets + 1e-8);
    assert_eq!(r.thunder_wait_rounding, 0.);
    close(r.activation_rage_per_second, 0.);
    close(r.generated + r.refunded, r.spent + r.wasted);
    close(r.spent, 80. * r.rampage_per_second);
    close(
        1.5 * (blast + other + r.bloodthirst_per_second + r.rampage_per_second) + r.idle_fraction,
        1.,
    );
}

#[test]
#[cfg_attr(
    debug_assertions,
    ignore = "joint Avatar proc and extension balances for release builds"
)]
fn double_bolts_extend_avatar_without_duplicating_manual_grants() {
    let mut ids = REQUIRED.to_vec();
    ids.extend([117413, 117394, 136068]); // Crashing Thunder, Flashing Skies, Capacitance
    let plain = solve(&ids).unwrap();
    check(&plain, &ids);
    ids.push(117402);
    let storm = solve(&ids).unwrap();
    check(&storm, &ids);
    assert!(storm.avatar_uptime > plain.avatar_uptime);
    assert!(storm.blast_granted_per_second > plain.blast_granted_per_second);
    assert!(storm.dps > plain.dps);
}

#[test]
#[cfg_attr(
    debug_assertions,
    ignore = "joint Avatar proc balance for release builds"
)]
fn ordinary_lightning_alone_can_trigger_avatar() {
    let mut ids = REQUIRED.to_vec();
    ids.extend([117413, 117402]);
    let storm = solve(&ids).unwrap();
    check(&storm, &ids);
    assert!(storm.avatar_procs_per_second > 0.);
    assert_eq!(storm.avatar_extensions_per_second, 0.);
}

#[test]
#[cfg_attr(debug_assertions, ignore = "variable-delay cooldown product")]
fn background_anger_conserves_gross_time_and_bloodbath_ticks() {
    let ids = [
        117400, 117402, 117404, 112281, 119139, 134032, 112300, 112279,
    ];
    for hp in [100., 15.] {
        let r = solve_phase(&ids, hp).unwrap();
        let casts = r.recklessness_per_second;
        assert!(casts > 1. / 90.);
        close(
            90. * casts,
            1. + r.anger_reduction_per_second - r.anger_excess_per_second,
        );
        close(r.anger_reduction_per_second, r.spent / 20.);
        assert!(r.anger_excess_per_second > 0.);
        close(r.recklessness_uptime, 12. * casts);
        close(r.avatar_uptime, 4. * r.avatar_procs_per_second);
        assert!(r.overlap > 0. && r.overlap < r.recklessness_uptime.min(r.avatar_uptime));
        close(r.bloodbath_ticks_per_second, 2. * r.bloodbath_per_second);
        assert!(r.bloodbath_dot_dps > 0.);
    }
}

#[test]
#[cfg_attr(
    debug_assertions,
    ignore = "Berserk marks on the periodic Thane product"
)]
fn background_berserk_is_a_conditional_reward_on_the_same_rage_and_bolt_law() {
    let ids = [
        117400, 117402, 117404, 112281, 119139, 134032, 112300, 112279, 137004,
    ];
    let base = solve(&ids[..8]).unwrap();
    let stacked = solve(&ids).unwrap();
    close(stacked.rampage_per_second, base.rampage_per_second);
    close(
        stacked.berserker.granted_per_second,
        stacked.rampage_per_second,
    );
    close(
        stacked.berserker.mean_stacks,
        8. * stacked.berserker.granted_per_second,
    );
    close(stacked.recklessness_uptime, base.recklessness_uptime);
    close(stacked.power.procs_per_second, base.power.procs_per_second);
    close(stacked.lightning_per_second, base.lightning_per_second);
    assert!(stacked.rampage_dps > 1.1 * base.rampage_dps);
    assert!(stacked.bloodbath_dot_dps > base.bloodbath_dot_dps);
    assert!(stacked.lightning_dps > base.lightning_dps);
    assert!(stacked.weapon_dps > base.weapon_dps);
}
