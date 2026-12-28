use retail_formulas::{
    armor::Armor,
    fury::{
        analytical::Failure,
        equipped::ItemStats,
        priority::Branch,
        rotation::{Grid, Resolution, RotationRates, Target},
        Fury,
    },
    stock::Weapon,
};

fn gear() -> ItemStats {
    ItemStats {
        strength: 1300.,
        ratings: [600., 1000., 1000., 100.],
        ..Default::default()
    }
}

fn calc(
    branch: Branch,
    grid: impl Into<Resolution>,
    extra: &[(u32, u8)],
    armor: impl Into<Target>,
) -> Result<RotationRates, Failure> {
    let mut entries = vec![
        (112182, 1),
        (112216, 1),
        (112261, 1),
        (112265, 1),
        (112259, 1),
        (112277, 1),
        (112268, 1),
        (112299, 2),
        (112255, 1),
        (112272, 1),
        (119112, 1),
    ];
    entries.extend_from_slice(extra);
    let build = Fury::new(&entries).unwrap();
    let mh = Weapon {
        min: 300.,
        max: 420.,
        speed: 3.6,
        dps: 100.,
    };
    let oh = Weapon {
        min: 270.,
        max: 378.,
        speed: 3.6,
        dps: 90.,
    };
    build.rotation(
        branch,
        "pandaren",
        &[gear()],
        false,
        [&mh, &oh],
        armor,
        grid,
    )
}

fn close(x: f64, y: f64) {
    assert!((x - y).abs() < 1e-8, "{x} vs {y}");
}

#[test]
fn shared_resource_law_matches_full_rate_balances_in_both_lists() {
    for branch in [Branch::Slayer, Branch::Thane] {
        let r = calc(branch, Grid::Five, &[], Armor::RAID_90).unwrap();
        assert!(r.residual < 1e-11);
        close(r.spent, 80. * r.rampage_per_second);
        close(r.refunded, 8. * 0.20 * r.rampage_per_second);
        close(r.generated + r.refunded - r.wasted, r.spent);
        close(
            r.dps,
            r.weapon_dps + r.bloodthirst_dps + r.raging_blow_dps + r.rampage_dps + r.whirlwind_dps,
        );
        assert!(
            r.weapon_dps > 0.
                && r.rampage_per_second > 0.
                && r.bloodthirst_per_second > 0.
                && r.raging_blow_per_second > 0.
        );
        assert!((0. ..=1.).contains(&r.enrage_uptime));
        if branch == Branch::Slayer {
            assert!(r.whirlwind_per_second > 0.);
            close(r.idle_fraction, 0.);
        } else {
            assert!(r.idle_fraction > 0.);
            close(r.whirlwind_per_second, 0.);
        }
    }
}

#[test]
fn target_armor_does_not_change_frequencies_or_rage() {
    let normal = calc(Branch::Slayer, Grid::Five, &[], Armor::RAID_90).unwrap();
    let naked = calc(
        Branch::Slayer,
        Grid::Five,
        &[],
        Armor {
            effective_armor: 0.,
            ..Armor::RAID_90
        },
    )
    .unwrap();
    close(normal.dps, naked.dps * 0.7);
    close(normal.generated, naked.generated);
    close(normal.enrage_uptime, naked.enrage_uptime);
}

#[test]
fn unsupported_cooldown_interactions_are_explicit() {
    for (branch, entries) in [
        (Branch::Slayer, vec![(112285, 1)]),
        (Branch::Slayer, vec![(112281, 1), (117411, 1)]),
        (Branch::Thane, vec![(112285, 1), (112301, 1)]),
        (Branch::Thane, vec![(112281, 1), (112301, 1)]),
        (Branch::Slayer, vec![(112281, 1), (112301, 1), (117411, 1)]),
        (Branch::Thane, vec![(119139, 1)]),
    ] {
        assert!(matches!(
            calc(branch, Grid::Five, &entries, Armor::RAID_90),
            Err(Failure::UnsupportedTalent(_))
        ));
    }
}

#[test]
fn anger_management_requires_a_supported_recklessness_clock() {
    for (branch, entries) in [
        (Branch::Slayer, vec![(134032, 1)]),
        (Branch::Thane, vec![(112281, 1), (134032, 1)]),
        (Branch::Thane, vec![(112285, 1), (134032, 1)]),
    ] {
        assert!(matches!(
            calc(branch, Grid::Five, &entries, phase(100.)),
            Err(Failure::UnsupportedTalent(134032))
        ));
    }
}

#[test]
#[cfg_attr(
    debug_assertions,
    ignore = "rage-dependent cooldown products for release builds"
)]
fn anger_management_credits_gross_rampage_cost_and_preserves_aura_time() {
    let extra = [
        (112281, 1),
        (134032, 1),
        (119139, 1),
        (137004, 1),
        (137003, 2),
        (137002, 1),
    ];
    for (n, duration, active_cost, active_credit) in [(2, 12., 80., 4.), (6, 18., 50., 2.5)] {
        let r = calc(Branch::Slayer, Grid::Five, &extra[..n], phase(100.)).unwrap();
        assert!(r.residual < 1e-10);
        close(r.execute_per_second, 0.);
        let active = r.berserker.rampage_reck_per_second;
        let plain = r.rampage_per_second - active;
        assert!(active > 0. && plain > 0.);
        // Frothing refunds 10% with probability 0.2, after the full cost
        // has earned credit. Only active rank-four Rampages cost 50 rage.
        close(r.spent, 80. * plain + active_cost * active);
        close(r.refunded, 0.02 * r.spent);
        close(r.generated + r.refunded, r.spent + r.wasted);
        close(
            r.anger_reduction_per_second,
            4. * plain + active_credit * active,
        );
        close(r.anger_reduction_per_second, r.spent / 20.);

        let period = 1. / r.recklessness_per_second;
        assert!(period > duration && period < 90.);
        close(r.recklessness_uptime * period, duration);
        // The last step can overshoot by at most one GCD and one credit:
        // even at rank four a Rampage outside Recklessness earns 4 s.
        let excess = r.anger_excess_per_second * period;
        assert!(excess > 0. && excess < 1.5 + 4.);
        close(period * (1. + r.anger_reduction_per_second), 90. + excess);
    }
}

#[test]
#[cfg_attr(
    debug_assertions,
    ignore = "periodic Markov products for release builds"
)]
fn cooldown_windows_preserve_joint_rage_and_holding_times() {
    for (branch, extra) in [
        (Branch::Slayer, vec![(112281, 1)]),
        (Branch::Thane, vec![(112281, 1), (112285, 1)]),
    ] {
        let r = calc(branch, Grid::Five, &extra, phase(15.)).unwrap();
        assert!(r.residual <= 1e-10);
        close(r.anger_reduction_per_second, 0.);
        close(r.anger_excess_per_second, 0.);
        close(r.spent, 80. * r.rampage_per_second + r.execute_spend);
        close(r.generated + r.refunded - r.wasted, r.spent);
        assert!(r.execute_per_second > 0.);
        let period = 1. / r.recklessness_per_second;
        assert!((90. ..93.).contains(&period));
        close(r.recklessness_uptime * period, 12.);
        if branch == Branch::Thane {
            close(r.avatar_uptime * period, 20.);
            close(r.overlap, r.recklessness_uptime);
            close(r.avatar_per_second, r.recklessness_per_second);
        } else {
            close(r.avatar_uptime + r.avatar_per_second + r.overlap, 0.);
            close(r.idle_fraction, 0.);
        }
    }
}

#[test]
#[cfg_attr(
    debug_assertions,
    ignore = "coupled cooldown and bleed products for release builds"
)]
fn reckless_abandon_accounts_for_grants_replacements_and_rolling_bleed() {
    let extra = [(112281, 1), (119139, 1)];
    let run = |armor| {
        calc(
            Branch::Slayer,
            Grid::Five,
            &extra,
            Target {
                health_pct: 15.,
                armor,
            },
        )
        .unwrap()
    };
    let r = run(Armor::RAID_90);
    let bare = run(Armor {
        effective_armor: 0.,
        ..Armor::RAID_90
    });
    close(r.bloodbath_dot_dps, bare.bloodbath_dot_dps);
    close(
        r.dps - r.bloodbath_dot_dps,
        0.7 * (bare.dps - bare.bloodbath_dot_dps),
    );
    close(
        r.activation_rage_per_second,
        50. * r.recklessness_per_second,
    );
    assert!(r.activation_waste_per_second > 0. && r.activation_waste_per_second <= r.wasted);
    close(r.generated + r.refunded - r.wasted, r.spent);
    close(r.spent, 80. * r.rampage_per_second + r.execute_spend);
    assert!(r.bloodbath_dps > 0. && r.bloodbath_dot_dps > 0. && r.crushing_blow_dps > 0.);
    assert!(
        r.bloodthirst_per_second > r.bloodbath_per_second
            && r.raging_blow_per_second > r.crushing_blow_per_second
    );
    close(r.bloodbath_ticks_per_second, 2. * r.bloodbath_per_second);
    close(
        r.dps,
        r.weapon_dps
            + r.bloodthirst_dps
            + r.raging_blow_dps
            + r.whirlwind_dps
            + r.rampage_dps
            + r.execute_dps
            + r.bloodbath_dps
            + r.bloodbath_dot_dps
            + r.crushing_blow_dps,
    );
}

#[test]
#[cfg_attr(
    debug_assertions,
    ignore = "Thane activation product for release builds"
)]
fn crushing_blow_grants_one_lightning_attempt_for_both_hands() {
    let extra = [(112281, 1), (119139, 1), (117400, 1), (117389, 1)];
    let r = calc(Branch::Thane, Grid::Five, &extra, phase(15.)).unwrap();
    close(
        r.lightning_per_second,
        (r.raging_blow_per_second + r.crushing_blow_per_second + r.execute_per_second) * 0.325,
    );
    close(r.bloodbath_ticks_per_second, 2. * r.bloodbath_per_second);
    assert!(r.crushing_blow_per_second > 0. && r.bloodbath_per_second > 0.);
    close(r.generated + r.refunded - r.wasted, r.spent);
}

#[test]
fn thane_procs_are_counted_once_and_bypass_physical_armor() {
    let extra = [(112205, 1), (117400, 1), (117413, 1), (117389, 1)];
    let r = calc(Branch::Thane, Grid::Five, &extra, Armor::RAID_90).unwrap();
    let bare = calc(
        Branch::Thane,
        Grid::Five,
        &extra,
        Armor {
            effective_armor: 0.,
            ..Armor::RAID_90
        },
    )
    .unwrap();
    close(
        r.lightning_per_second,
        (r.raging_blow_per_second + r.clap_per_second) * 0.325,
    );
    close(r.lightning_dps, bare.lightning_dps);
    close(
        r.dps - r.lightning_dps,
        (bare.dps - bare.lightning_dps) * 0.70,
    );
    assert!(r.clap_dps > 0. && r.lightning_dps > 0.);
    close(r.spent, 80. * r.rampage_per_second);
    close(r.spent + r.wasted, r.refunded + r.generated);
    assert!(calc(Branch::Slayer, Grid::Five, &extra, Armor::RAID_90).is_err());
}

#[test]
fn thane_talents_require_lightning_strikes_and_preserve_both_choice_nodes() {
    for id in [
        117404, 117405, 136069, 117397, 117414, 117395, 118836, 118835,
    ] {
        for branch in [Branch::Thane, Branch::Slayer] {
            let extra = if branch == Branch::Thane {
                vec![(id, 1)]
            } else {
                vec![(id, 1), (117400, 1)]
            };
            assert_eq!(
                calc(branch, Grid::Five, &extra, Armor::RAID_90).unwrap_err(),
                Failure::UnsupportedTalent(id)
            );
        }
    }
    for (a, b) in [(117395, 118836), (117414, 118835)] {
        assert!(matches!(
            Fury::new(&[(117400, 1), (a, 1), (b, 1)]),
            Err(retail_formulas::Error::Choice)
        ));
    }
}

#[test]
fn thane_passives_modify_only_their_own_damage_terms() {
    let run = |entries: &[u32]| {
        let mut extra = vec![
            (112205, 1),
            (117400, 1),
            (117413, 1),
            (117389, 1),
            (112266, 2),
        ];
        extra.extend(entries.iter().map(|&id| (id, 1)));
        calc(Branch::Thane, Grid::Five, &extra, Armor::RAID_90).unwrap()
    };
    let base = run(&[]);
    assert!(base.bloodthirst_dps > 0. && base.rampage_dps > 0. && base.lightning_dps > 0.);
    // At constant crit, Conductivity multiplies the direct bolt by 1.10
    // and only its bonus on a critical hit by a second 1.10.
    let crit = Fury::new(&[])
        .unwrap()
        .precombat("pandaren", &[gear()], false)
        .unwrap()
        .crit;
    let bolt = 1.10 * (1. + 1.10 * crit) / (1. + crit);
    for (entries, strength, conductivity) in [
        (&[117405][..], 1.25, 1.),
        (&[136069], 1., bolt),
        (&[117405, 136069], 1.25, bolt),
    ] {
        let r = run(entries);
        close(r.bloodthirst_dps, strength * base.bloodthirst_dps);
        close(r.rampage_dps, strength * base.rampage_dps);
        close(r.lightning_dps, conductivity * base.lightning_dps);
        close(
            r.dps - base.dps,
            (strength - 1.) * (base.bloodthirst_dps + base.rampage_dps)
                + (conductivity - 1.) * base.lightning_dps,
        );
        close(r.lightning_per_second, base.lightning_per_second);
        close(r.generated, base.generated);
        close(r.spent, base.spent);
    }
    // One target, no Storm Bolt or Intervene, no incoming damage and
    // no offensive multiplier driven by the warrior's own health.
    for id in [117397, 117414, 117395, 118836, 118835] {
        let r = run(&[id]);
        assert_eq!((r.states, r.transitions), (base.states, base.transitions));
        close(r.dps, base.dps);
        close(r.lightning_dps, base.lightning_dps);
        close(r.generated, base.generated);
        close(r.spent, base.spent);
        close(r.enrage_uptime, base.enrage_uptime);
    }
}

#[test]
#[cfg_attr(
    debug_assertions,
    ignore = "periodic Markov products for release builds"
)]
fn thane_passives_compose_with_snap_avatar_and_reckless_abandon() {
    let mut extra = vec![
        (112205, 1),
        (117400, 1),
        (117413, 1),
        (117389, 1),
        (117382, 1),
        (118833, 1),
        (112281, 1),
        (112285, 1),
        (119139, 1),
    ];
    let base = calc(Branch::Thane, Grid::Five, &extra, Armor::RAID_90).unwrap();
    extra.extend([117405, 136069, 117397, 117414, 118836].map(|id| (id, 1)));
    let r = calc(Branch::Thane, Grid::Five, &extra, Armor::RAID_90).unwrap();
    verify_charges(&r, true);
    assert!(r.bloodbath_dot_dps > 0. && r.bloodbath_dps > 0.);
    close(r.bloodbath_dot_dps, base.bloodbath_dot_dps);
    close(r.bloodbath_dps, 1.25 * base.bloodbath_dps);
    close(r.bloodthirst_dps, 1.25 * base.bloodthirst_dps);
    close(r.rampage_dps, 1.25 * base.rampage_dps);
    close(r.lightning_per_second, base.lightning_per_second);
    assert!(r.lightning_dps > 1.10 * base.lightning_dps);
    close(r.blast_dps, base.blast_dps);
    close(r.generated, base.generated);
    close(
        r.dps - base.dps,
        0.25 * (base.bloodbath_dps + base.bloodthirst_dps + base.rampage_dps) + r.lightning_dps
            - base.lightning_dps,
    );
}

#[test]
fn dominance_adds_damage_without_modifying_a_rotation_that_has_no_execute() {
    let base = calc(Branch::Slayer, Grid::Five, &[], Armor::RAID_90).unwrap();
    let r = calc(Branch::Slayer, Grid::Five, &[(117411, 1)], Armor::RAID_90).unwrap();
    assert!(r.slayer_per_second > 0. && r.slayer_dps > 0.);
    close(r.dps - r.slayer_dps, base.dps);
    close(r.bloodthirst_per_second, base.bloodthirst_per_second);
    close(r.generated, base.generated);
    assert!(calc(Branch::Thane, Grid::Five, &[(117411, 1)], Armor::RAID_90).is_err());
}

#[test]
fn conditional_slayer_matches_expanded_99325_row_control() {
    // Independent Rust balance from c2d41d2, with the PRD counter and ICD
    // explicitly in the base state. These are rounded regression outputs,
    // never inputs to the model.
    let r = calc(Branch::Slayer, Grid::Five, &[(117411, 1)], Armor::RAID_90).unwrap();
    assert!(r.residual < 1e-11);
    assert_eq!((r.states, r.transitions), (3264, 20868));
    assert!((r.dps - 16916.696864).abs() < 1e-6);
    assert!((r.slayer_dps - 3398.500124).abs() < 1e-6);
    close(r.slayer_per_second, 0.10824989);
    close(r.enrage_uptime, 0.66070906);
}

fn phase(health_pct: f64) -> Target {
    Target {
        health_pct,
        armor: Armor::RAID_90,
    }
}

#[test]
fn deep_wounds_rejects_unsupported_cooldown_and_imminent_demise_products() {
    // Each companion build is valid on its own. In particular Avatar
    // needs the Thane list and Imminent Demise needs both prerequisites.
    for (branch, extra) in [
        (Branch::Slayer, vec![(112281, 1), (136451, 1)]),
        (Branch::Thane, vec![(112281, 1), (136451, 1)]),
        (Branch::Thane, vec![(112285, 1), (136451, 1)]),
        (
            Branch::Slayer,
            vec![(136451, 1), (117411, 1), (112301, 1), (117385, 1)],
        ),
    ] {
        assert_eq!(
            calc(branch, Grid::Five, &extra, phase(15.)).unwrap_err(),
            Failure::UnsupportedTalent(136451)
        );
    }
}

#[test]
fn deep_wounds_moves_thane_execute_ahead_of_ordinary_raging_blow() {
    use retail_formulas::fury::priority::{Action::*, Conditions, Priority};
    let policy = Priority::prepare(Branch::Thane).unwrap();
    let choose = |deep_wounds, hack_and_slash| {
        policy
            .choose(
                Conditions {
                    rage: 40.,
                    deep_wounds,
                    hack_and_slash,
                    ..Default::default()
                },
                |a| matches!(a, Execute | RagingBlow),
            )
            .unwrap()
    };
    assert_eq!(choose(false, false), Some(RagingBlow)); // lines 100, 103
    assert_eq!(choose(true, false), Some(Execute)); // line 99
    assert_eq!(choose(true, true), Some(RagingBlow)); // line 95
}

#[test]
#[cfg_attr(
    debug_assertions,
    ignore = "rolling bleed distribution for release builds"
)]
fn deep_wounds_conserves_six_tick_weights_per_execute_in_both_lists() {
    let extra = [(136451, 1)];
    for branch in [Branch::Slayer, Branch::Thane] {
        let healthy = calc(branch, Grid::Five, &extra, phase(100.)).unwrap();
        close(healthy.execute_per_second, 0.);
        close(healthy.wounds_dps, 0.);
        close(healthy.wounds_ticks_per_second, 0.);
        close(healthy.wounds_effective_ticks_per_second, 0.);
        close(healthy.wounds_uptime, 0.);

        let plain = calc(branch, Grid::Five, &[], phase(15.)).unwrap();
        let r = calc(branch, Grid::Five, &extra, phase(15.)).unwrap();
        assert!(r.execute_per_second > 0. && r.wounds_dps > 0.);
        assert!(r.wounds_uptime > 0. && r.wounds_uptime <= 1. + 1e-7);
        assert!((r.wounds_uptime - r.wounds_ticks_per_second).abs() < 1e-7);
        assert!((r.wounds_effective_ticks_per_second - 6. * r.execute_per_second).abs() < 1e-7);
        // Refresh redistributes pending weight, never loses it. Each
        // physical tick can pay out more than one unit of damage.
        assert!(r.wounds_ticks_per_second <= r.wounds_effective_ticks_per_second + 1e-7);
        close(r.spent + r.wasted, r.generated + r.refunded);
        close(
            r.dps,
            r.weapon_dps
                + r.execute_dps
                + r.raging_blow_dps
                + r.bloodthirst_dps
                + r.whirlwind_dps
                + r.rampage_dps
                + r.wounds_dps,
        );
        if branch == Branch::Slayer {
            close(r.dps - r.wounds_dps, plain.dps);
            close(r.execute_per_second, plain.execute_per_second);
            close(r.raging_blow_per_second, plain.raging_blow_per_second);
            close(r.rampage_per_second, plain.rampage_per_second);
            close(r.spent, plain.spent);
            close(r.enrage_uptime, plain.enrage_uptime);
        } else {
            assert!((r.execute_per_second - plain.execute_per_second).abs() > 1e-8);
        }
    }
}

#[test]
fn execute_uses_rage_from_the_same_state_as_rampage() {
    for branch in [Branch::Slayer, Branch::Thane] {
        let run = |pct| calc(branch, Grid::Five, &[], phase(pct)).unwrap();
        let healthy = run(20.01);
        let wounded = run(20.);
        close(healthy.execute_dps, 0.);
        close(healthy.execute_spend, 0.);
        close(healthy.execute_per_second, 0.);
        assert!(wounded.execute_per_second > 0. && wounded.execute_dps > 0.);
        assert!(wounded.rampage_per_second < healthy.rampage_per_second);
        let cost = wounded.execute_spend / wounded.execute_per_second;
        assert!(cost > 20. && cost < 40.);
        close(
            wounded.spent,
            80. * wounded.rampage_per_second + wounded.execute_spend,
        );
        close(
            wounded.spent + wounded.wasted,
            wounded.generated + wounded.refunded,
        );
        close(
            wounded.dps,
            wounded.weapon_dps
                + wounded.execute_dps
                + wounded.raging_blow_dps
                + wounded.bloodthirst_dps
                + wounded.whirlwind_dps
                + wounded.rampage_dps,
        );
    }
}

#[test]
fn improved_execute_and_massacre_change_the_rotation_at_thirty_five_percent() {
    let extra = [(112279, 1), (112300, 1)];
    let run = |pct| calc(Branch::Slayer, Grid::Five, &extra, phase(pct)).unwrap();
    let before = run(35.001);
    let after = run(35.);
    close(before.execute_per_second, 0.);
    close(after.execute_spend, 0.);
    assert!(after.execute_dps > 0.);
    assert!(after.generated > before.generated);
    assert!(after.rampage_per_second > before.rampage_per_second);
    close(after.spent, 80. * after.rampage_per_second);
    close(after.spent + after.wasted, after.generated + after.refunded);
}

#[test]
fn execute_checks_lightning_once_and_rejects_bad_target_health() {
    let extra = [(117400, 1)];
    let r = calc(Branch::Thane, Grid::Five, &extra, phase(15.)).unwrap();
    close(
        r.lightning_per_second,
        0.25 * (r.raging_blow_per_second + r.execute_per_second),
    );
    for pct in [0., 100.1, -1., f64::NAN] {
        assert!(calc(Branch::Thane, Grid::Five, &[], phase(pct)).is_err());
    }
}

#[test]
fn phase_conditioning_preserves_the_stationary_resource_balance() {
    let run = |weapon_bins| {
        calc(
            Branch::Slayer,
            Resolution {
                rage: Grid::Five,
                weapon_bins,
            },
            &[],
            phase(15.),
        )
    };
    assert!(run(0).is_err());
    let paired = run(2).unwrap();
    let uniform = run(1).unwrap();
    assert!(paired.states > uniform.states);
    assert!(paired.rampage_per_second < uniform.rampage_per_second);
    close(
        paired.spent,
        paired.execute_spend + 80. * paired.rampage_per_second,
    );
    close(
        paired.generated + paired.refunded,
        paired.spent + paired.wasted,
    );
    assert!(paired.residual < 1e-10);
}

#[test]
fn executioner_and_dominance_share_a_single_proc_law() {
    let run = |extra: &[(u32, u8)]| calc(Branch::Slayer, Grid::Five, extra, phase(15.)).unwrap();
    let base = run(&[]);
    let active = run(&[(117411, 1)]);
    let stacks = active.executioner.unwrap();
    assert!(stacks.at_execute > 0. && stacks.at_execute < 5.);
    assert!(stacks.uptime > 0. && stacks.uptime < 1.);
    assert!((stacks.mean_stacks - 12. * active.slayer_per_second).abs() < 0.001);
    assert!(stacks.overflow_bound > 0. && stacks.overflow_bound < 0.001);
    close(active.execute_dps - base.execute_dps, stacks.bonus_dps);
    close(active.dps - base.dps, stacks.bonus_dps + active.slayer_dps);
    close(active.execute_per_second, base.execute_per_second);
    close(active.generated, base.generated);
    assert!(base.executioner.is_none());
}

#[test]
fn mercy_and_focus_require_dominance_and_change_execute_rewards() {
    let run = |extra: &[(u32, u8)]| calc(Branch::Slayer, Grid::Five, extra, phase(15.));
    for id in [117381, 136075] {
        assert_eq!(run(&[(id, 1)]).unwrap_err(), Failure::UnsupportedTalent(id));
    }
    let base = run(&[(117411, 1)]).unwrap();
    let mercy = run(&[(117411, 1), (117381, 1)]).unwrap();
    let focus = run(&[(117411, 1), (117381, 1), (136075, 1)]).unwrap();
    assert!(mercy.execute_dps > base.execute_dps);
    assert!(focus.execute_dps > mercy.execute_dps);
    assert!(focus.executioner.unwrap().at_execute > mercy.executioner.unwrap().at_execute);
    close(focus.execute_per_second, base.execute_per_second);
    close(focus.slayer_per_second, base.slayer_per_second);
}

#[test]
fn sudden_death_above_the_execute_threshold_consumes_stacks_and_rage() {
    let r = calc(Branch::Slayer, Grid::Five, &[(112301, 1)], phase(100.)).unwrap();
    assert!(r.sudden_death_attempts_per_second > r.sudden_death_per_second);
    assert!(r.sudden_death_per_second >= r.sudden_death_consumed_per_second);
    assert!(r.sudden_death_uptime > 0. && r.sudden_death_uptime < 1.);
    close(r.sudden_death_consumed_per_second, r.execute_per_second);
    assert!(r.execute_dps > 0.);
    assert!((20. ..=40.).contains(&(r.execute_spend / r.execute_per_second)));
    close(r.spent, 80. * r.rampage_per_second + r.execute_spend);
    close(r.generated + r.refunded, r.spent + r.wasted);
    assert!(r.residual < 1e-10);
}

#[test]
fn imminent_demise_requires_both_its_proc_and_its_reward() {
    for parent in [112301, 117411] {
        assert_eq!(
            calc(
                Branch::Slayer,
                Grid::Five,
                &[(117385, 1), (parent, 1)],
                phase(100.)
            )
            .unwrap_err(),
            Failure::UnsupportedTalent(117385)
        );
    }
    assert!(calc(
        Branch::Thane,
        Grid::Five,
        &[(117411, 1), (112301, 1), (117385, 1)],
        phase(100.)
    )
    .is_err());
}

#[test]
#[cfg_attr(debug_assertions, ignore = "large coupled balance for release builds")]
fn every_third_slayer_strike_feeds_back_into_execute_and_rage() {
    let extra = [(117411, 1), (112301, 1), (117385, 1)];
    let combined = calc(Branch::Slayer, Grid::Five, &extra, phase(100.)).unwrap();
    let regular = calc(Branch::Slayer, Grid::Five, &extra[..2], phase(100.)).unwrap();
    assert!(combined.residual < 1e-10);
    assert!(combined.slayer_per_second > 0.);
    close(
        combined.imminent_demise_per_second * 3.,
        combined.slayer_per_second,
    );
    close(
        combined.sudden_death_per_second,
        combined.imminent_demise_per_second + combined.sudden_death_rppm_per_second,
    );
    // Regular attacks on every GCD imply the same natural renewal rate.
    close(
        combined.sudden_death_rppm_per_second,
        regular.sudden_death_per_second,
    );
    close(
        combined.execute_per_second,
        combined.sudden_death_consumed_per_second,
    );
    assert!(combined.execute_per_second > regular.execute_per_second);
    assert!(combined.executioner.unwrap().at_execute > 0.);
    close(
        combined.generated + combined.refunded,
        combined.wasted + combined.spent,
    );
    close(
        combined.spent,
        80. * combined.rampage_per_second + combined.execute_spend,
    );
}

fn verify_charges(r: &RotationRates, snap: bool) {
    close(
        r.blast_granted_per_second,
        0.35 * (r.bloodthirst_per_second + r.bloodbath_per_second)
            + f64::from(snap) * r.recklessness_per_second,
    );
    close(
        r.blast_granted_per_second,
        r.blast_per_second + r.blast_expired_per_second + r.blast_wasted_per_second,
    );
    assert!(r.blast_per_second > 0. && r.clap_per_second > 0.);
    assert!(r.blast_uptime > 0. && r.blast_uptime < 1.);
    close(r.generated + r.refunded - r.wasted, r.spent);
    close(
        r.dps,
        r.weapon_dps
            + r.bloodthirst_dps
            + r.raging_blow_dps
            + r.rampage_dps
            + r.whirlwind_dps
            + r.execute_dps
            + r.clap_dps
            + r.blast_dps
            + r.lightning_dps
            + r.bloodbath_dps
            + r.crushing_blow_dps
            + r.bloodbath_dot_dps,
    );
}

#[test]
#[cfg_attr(
    debug_assertions,
    ignore = "full charge distribution for release builds"
)]
fn flashing_skies_gives_one_extra_bolt_and_stormstrike_ignores_armor() {
    let extra = [
        (112205, 1),
        (117400, 1),
        (117413, 1),
        (117382, 1),
        (117394, 1),
        (118834, 1),
    ];
    let run = |armor| calc(Branch::Thane, Grid::Five, &extra, armor).unwrap();
    let r = run(Armor::RAID_90);
    verify_charges(&r, false);
    close(r.blast_lightning_per_second, 1.25 * r.blast_per_second);
    close(
        r.lightning_per_second,
        0.25 * (r.clap_per_second + r.raging_blow_per_second) + r.blast_lightning_per_second,
    );
    let naked = run(Armor {
        effective_armor: 0.,
        ..Armor::RAID_90
    });
    close(r.clap_dps, 0.7 * naked.clap_dps);
    close(r.blast_dps, naked.blast_dps);
    close(r.lightning_dps, naked.lightning_dps);
}

#[test]
#[cfg_attr(
    debug_assertions,
    ignore = "periodic Markov products for release builds"
)]
fn snap_grants_a_charge_with_zero_activation_rage_and_does_not_reset_clap() {
    let extra = [
        (112205, 1),
        (117400, 1),
        (117413, 1),
        (117389, 1),
        (117382, 1),
        (118833, 1),
        (112281, 1),
        (112285, 1),
    ];
    let r = calc(Branch::Thane, Grid::Five, &extra, Armor::RAID_90).unwrap();
    verify_charges(&r, true);
    close(r.activation_rage_per_second, 0.);
    assert!(r.recklessness_per_second > 0.);
    assert!(r.blast_lightning_per_second > 0.325 * r.blast_per_second);
    assert!(r.blast_lightning_per_second < 1.3 * 0.325 * r.blast_per_second);
    // 6s shared cooldown at 25% haste.
    assert!(r.clap_per_second + r.blast_per_second <= 1.25 / 6.);
}

#[test]
#[cfg_attr(
    debug_assertions,
    ignore = "Burst of Power and simultaneous Lightning Strikes"
)]
fn power_counts_each_pair_once_and_resets_the_consuming_strike() {
    let mut entries = vec![
        (112205, 1),
        (117400, 1),
        (117413, 1),
        (117382, 1),
        (117394, 1),
    ];
    let base = calc(Branch::Thane, Grid::Five, &entries, Armor::RAID_90).unwrap();
    assert_eq!(base.power.procs_per_second, 0.);
    entries.push((117404, 1));
    let r = calc(Branch::Thane, Grid::Five, &entries, Armor::RAID_90).unwrap();
    let power = r.power;
    let double = 0.25 * r.blast_per_second;
    let single = r.lightning_per_second - 2. * double;
    close(
        power.procs_per_second,
        single * 0.15 + double * (1. - 0.85_f64.powi(2)),
    );
    close(
        2. * power.procs_per_second,
        power.consumed_per_second + power.wasted_per_second + power.expired_per_second,
    );
    close(power.rage_per_second, 2. * power.consumed_per_second);
    close(r.generated + r.refunded, r.spent + r.wasted);
    assert!(power.wasted_per_second > 0. && power.uptime > 0. && power.uptime < 1.);
    assert!(r.bloodthirst_per_second > base.bloodthirst_per_second);
    assert!(
        r.bloodthirst_dps / r.bloodthirst_per_second
            > base.bloodthirst_dps / base.bloodthirst_per_second
    );
    assert!(r.residual < 1e-10);
}

#[test]
#[cfg_attr(
    debug_assertions,
    ignore = "Recklessness with a shared Bloodbath cooldown"
)]
fn power_consumption_crosses_the_reckless_abandon_boundary() {
    // A small build with ordinary bolts on Raging Blow and Crushing Blow.
    // The dot must account for every Bloodbath, including cooldown resets.
    let entries = [112261, 112265, 112277, 117400, 117404, 112281, 119139].map(|id| (id, 1));
    let weapon = Weapon {
        min: 300.,
        max: 420.,
        speed: 3.6,
        dps: 100.,
    };
    let r = Fury::new(&entries)
        .unwrap()
        .rotation(
            Branch::Thane,
            "pandaren",
            &[ItemStats {
                strength: 1300.,
                ..Default::default()
            }],
            false,
            [&weapon, &weapon],
            Armor::RAID_90,
            Grid::Five,
        )
        .unwrap();
    let p = r.power;
    assert!(p.consumed_per_second > 0.);
    assert!(
        p.rage_per_second > 2. * p.consumed_per_second
            && p.rage_per_second < 3. * p.consumed_per_second
    );
    close(p.procs_per_second, 0.15 * r.lightning_per_second);
    close(r.generated + r.refunded, r.spent + r.wasted);
    close(r.bloodbath_ticks_per_second, 2. * r.bloodbath_per_second);
}

#[test]
#[cfg_attr(
    debug_assertions,
    ignore = "joint cooldown and Sudden Death law for release builds"
)]
fn sudden_death_crosses_recklessness_and_its_replacement_attacks() {
    for abandon in [false, true] {
        let mut extra = vec![(112281, 1), (112301, 1)];
        if abandon {
            extra.push((119139, 1));
        }
        let r = calc(Branch::Slayer, Grid::Five, &extra, phase(100.)).unwrap();
        assert!(r.residual < 1e-10);
        assert!(r.sudden_death_attempts_per_second > r.sudden_death_per_second);
        assert!(r.sudden_death_per_second >= r.sudden_death_consumed_per_second);
        assert!(r.sudden_death_consumed_per_second > 0.);
        close(r.sudden_death_consumed_per_second, r.execute_per_second);
        close(r.generated + r.refunded, r.spent + r.wasted);
        close(r.spent, 80. * r.rampage_per_second + r.execute_spend);
        close(r.recklessness_uptime, 12. * r.recklessness_per_second);
        close(
            r.activation_rage_per_second,
            if abandon {
                50. * r.recklessness_per_second
            } else {
                0.
            },
        );
        assert_eq!(r.bloodbath_per_second > 0., abandon);
        assert_eq!(r.crushing_blow_per_second > 0., abandon);
        close(r.bloodbath_ticks_per_second, 2. * r.bloodbath_per_second);
    }
}

#[test]
#[cfg_attr(
    debug_assertions,
    ignore = "joint asynchronous strength rewards for release builds"
)]
fn berserker_conditions_spending_and_all_strength_rewards_on_the_same_state() {
    let extra = [
        (112281, 1),
        (119139, 1),
        (137004, 1),
        (137003, 2),
        (137002, 1),
    ];
    let run = |n| calc(Branch::Slayer, Grid::Five, &extra[..n], phase(15.)).unwrap();
    let base = run(2);
    let first = run(3);
    close(first.rampage_per_second, base.rampage_per_second);
    close(first.enrage_uptime, base.enrage_uptime);
    close(first.execute_per_second, base.execute_per_second);
    close(first.berserker.granted_per_second, first.rampage_per_second);
    assert!(first.bloodbath_dot_dps > base.bloodbath_dot_dps);
    assert!(first.execute_dps > base.execute_dps && first.weapon_dps > base.weapon_dps);
    assert!(first.rampage_dps > 1.10 * base.rampage_dps);
    let last = run(5);
    let b = last.berserker;
    close(last.recklessness_uptime, 18. * last.recklessness_per_second);
    close(b.mean_stacks, 8. * b.granted_per_second);
    close(last.generated + last.refunded, last.spent + last.wasted);
    close(
        last.spent - last.execute_spend,
        80. * last.rampage_per_second - 30. * b.rampage_reck_per_second,
    );
    close(last.refunded, 0.02 * (last.spent - last.execute_spend));
    let blocked =
        last.rampage_per_second + 3. * last.recklessness_per_second - b.granted_per_second;
    assert!(blocked > 0. && blocked <= last.recklessness_per_second + 1e-10);
    close(
        last.bloodbath_ticks_per_second,
        2. * last.bloodbath_per_second,
    );
}

#[test]
fn vicious_contempt_is_strictly_below_thirty_five_and_independent_of_execute() {
    for branch in [Branch::Thane, Branch::Slayer] {
        let run =
            |pct, entries: &[(u32, u8)]| calc(branch, Grid::Five, entries, phase(pct)).unwrap();
        let base = run(35., &[]);
        let at = run(35., &[(136448, 1)]);
        let below = run(34.99, &[(136448, 1)]);
        close(base.dps, at.dps);
        close(below.execute_per_second, 0.);
        close(below.bloodthirst_dps, base.bloodthirst_dps * 1.25);
        close(below.dps, base.dps + base.bloodthirst_dps * 0.25);
        close(below.generated, base.generated);
        close(below.enrage_uptime, base.enrage_uptime);
    }
}

#[test]
#[cfg_attr(
    debug_assertions,
    ignore = "periodic Markov products for release builds"
)]
fn vicious_contempt_stacks_with_crushing_force_but_not_on_the_bloodbath_bleed() {
    let run = |extra: &[(u32, u8)]| calc(Branch::Slayer, Grid::Five, extra, phase(15.)).unwrap();
    let mut selected = vec![(112281, 1), (119139, 1), (134226, 1)];
    let base = run(&selected);
    selected.push((136448, 1));
    let trained = run(&selected);
    assert!(base.bloodbath_dot_dps > 0.);
    close(trained.bloodbath_dot_dps, base.bloodbath_dot_dps);
    close(trained.bloodbath_dps, 1.25 * base.bloodbath_dps);
    close(trained.bloodthirst_dps, 1.25 * base.bloodthirst_dps);
    close(trained.execute_dps, base.execute_dps);
    close(
        trained.dps - base.dps,
        0.25 * (base.bloodthirst_dps + base.bloodbath_dps),
    );
}

#[test]
#[cfg_attr(
    debug_assertions,
    ignore = "joint Slayer proc and Execute distribution"
)]
fn slayers_malice_scales_the_two_attack_families_once_with_executioner() {
    let extra = vec![(112209, 1), (117411, 1), (117381, 1), (136075, 1)];
    for pct in [100., 15.] {
        let run = |selection: &[(u32, u8)]| {
            calc(Branch::Slayer, Grid::Five, selection, phase(pct)).unwrap()
        };
        let base = run(&extra);
        let mut selected = extra.clone();
        selected.push((117398, 1));
        let buffed = run(&selected);
        assert!(base.raging_blow_dps > 0.);
        assert_eq!(base.execute_dps > 0., pct < 20.);
        close(buffed.execute_dps, base.execute_dps * 1.15);
        close(buffed.raging_blow_dps, base.raging_blow_dps * 1.15);
        close(
            buffed.dps - base.dps,
            0.15 * (base.raging_blow_dps + base.execute_dps),
        );
        close(buffed.generated, base.generated);
        close(buffed.slayer_per_second, base.slayer_per_second);
        if pct < 20. {
            close(
                buffed.executioner.unwrap().bonus_dps,
                1.15 * base.executioner.unwrap().bonus_dps,
            );
        }
    }
}

#[test]
fn single_target_cleave_choices_only_buff_whirlwind_with_carving_blades() {
    assert!(matches!(
        Fury::new(&[(136452, 1), (137487, 1)]),
        Err(retail_formulas::Error::Choice)
    ));
    for branch in [Branch::Slayer, Branch::Thane] {
        let mut selected = vec![(112298, 1), (112209, 1)];
        if branch == Branch::Thane {
            selected.extend([(112205, 1), (117400, 1), (117413, 1)]);
        }
        let run =
            |selection: &[(u32, u8)]| calc(branch, Grid::Five, selection, phase(100.)).unwrap();
        let base = run(&selected);
        assert!(base.rampage_dps > 0.);
        assert_eq!(base.whirlwind_dps > 0., branch == Branch::Slayer);
        assert_eq!(base.clap_dps > 0., branch == Branch::Thane);
        for (choice, scale) in [(136452, 1.), (137487, 1.5)] {
            let mut active = selected.clone();
            active.extend([(choice, 1), (112260, 1)]);
            let r = run(&active);
            close(r.whirlwind_dps, base.whirlwind_dps * scale);
            close(r.dps, base.dps + (scale - 1.) * base.whirlwind_dps);
            close(r.clap_dps, base.clap_dps);
            close(r.rampage_dps, base.rampage_dps);
            close(r.generated, base.generated);
            close(r.enrage_uptime, base.enrage_uptime);
        }
    }
}

#[test]
#[cfg_attr(
    debug_assertions,
    ignore = "compare eight independent stationary solutions in release builds"
)]
fn shared_strike_modifiers_match_full_laws_including_delayed_hits_and_thunder_blast() {
    use retail_formulas::fury::rotation::StrikeBonuses;
    let mh = Weapon {
        min: 300.,
        max: 420.,
        speed: 3.6,
        dps: 100.,
    };
    let oh = Weapon {
        min: 270.,
        max: 378.,
        speed: 3.6,
        dps: 90.,
    };
    for branch in [Branch::Slayer, Branch::Thane] {
        let mut fixed = vec![
            (112261, 1),
            (112265, 1),
            (112277, 1),
            (112182, 1),
            (112259, 1),
            (112255, 1),
            (112266, 2),
            (112296, 2),
            (136448, 1),
        ];
        if branch == Branch::Thane {
            fixed.extend([
                (112205, 1),
                (117400, 1),
                (117413, 1),
                (117382, 1),
                (117394, 1),
            ]);
        } else {
            fixed.extend([(117411, 1), (117398, 1), (137487, 1)]);
        }
        let target = phase(15.);
        let get = |entries: &[(u32, u8)]| {
            Fury::new(entries).unwrap().strike_damage(
                branch,
                "dwarf",
                &[gear()],
                false,
                [&mh, &oh],
                target,
                Grid::Five,
            )
        };
        let prepared = get(&fixed).unwrap();
        for mask in 0..4 {
            let b = StrikeBonuses {
                barbaric_training: mask & 1 != 0,
                crushing_force: mask & 2 != 0,
            };
            let mut active = fixed.clone();
            if b.barbaric_training {
                active.push((112209, 1));
            }
            if b.crushing_force {
                active.push((134226, 1));
            }
            let full = Fury::new(&active)
                .unwrap()
                .rotation(
                    branch,
                    "dwarf",
                    &[gear()],
                    false,
                    [&mh, &oh],
                    target,
                    Grid::Five,
                )
                .unwrap();
            let fast = prepared.rates(b).unwrap();
            close(full.dps, fast.dps);
            close(full.bloodthirst_dps, fast.bloodthirst_dps);
            close(full.raging_blow_dps, fast.raging_blow_dps);
            close(full.whirlwind_dps, fast.whirlwind_dps);
            close(full.clap_dps, fast.clap_dps);
            close(full.blast_dps, fast.blast_dps);
            close(full.lightning_dps, fast.lightning_dps);
            close(full.execute_dps, fast.execute_dps);
            close(full.rampage_dps, fast.rampage_dps);
            assert_eq!(fast.generated, full.generated);
            assert_eq!(fast.states, full.states);
            assert_eq!(fast.transitions, full.transitions);
            assert_eq!(fast.enrage_uptime, full.enrage_uptime);
            assert_eq!(fast.blast_dps > 0., branch == Branch::Thane);
            assert_eq!(fast.whirlwind_dps > 0., branch == Branch::Slayer);
        }
        for id in [112281, 112285, 112209, 134226] {
            let mut incompatible = fixed.clone();
            incompatible.push((id, 1));
            assert!(matches!(get(&incompatible),Err(Failure::UnsupportedTalent(t)) if t==id));
        }
    }
}

#[test]
fn all_talent_blockers_are_visible_without_dropping_the_first_failure() {
    // All five selections have an individual control. Their joint products
    // are not all available in this stationary Thane configuration.
    let extra = [
        (112281, 1),
        (136451, 1),
        (117400, 1),
        (117402, 1),
        (136068, 1),
        (136070, 1),
        (112301, 1),
    ];
    let build = Fury::new(&extra).unwrap();
    let blocked: Vec<_> = build.unsupported_rotation_talents(Branch::Thane).collect();
    assert_eq!(blocked, [117402, 136068, 112281, 136451, 136070]);
    assert!(matches!(
        calc(Branch::Thane, Grid::Five, &extra, phase(15.)),
        Err(Failure::UnsupportedTalent(117402))
    ));
    assert!(Fury::new(&[(112281, 1), (119139, 1)])
        .unwrap()
        .unsupported_rotation_talents(Branch::Thane)
        .next()
        .is_none());
}

#[test]
#[cfg_attr(
    debug_assertions,
    ignore = "coupled critical trigger graph for release builds"
)]
fn blood_strike_bonuses_preserve_the_base_policy_with_deft_experience() {
    for branch in [Branch::Slayer, Branch::Thane] {
        let run = |extra: &[(u32, u8)]| {
            let mut active = vec![(112292, 1)];
            active.extend_from_slice(extra);
            calc(branch, Grid::Five, &active, phase(100.)).unwrap()
        };
        let base = run(&[]);
        let drink = run(&[(136447, 1)]);
        let scent = run(&[(136454, 1)]);
        let both = run(&[(136447, 1), (136454, 1)]);
        assert!(drink.raging_blow_dps > base.raging_blow_dps);
        assert!(scent.bloodthirst_dps > base.bloodthirst_dps);
        close(drink.bloodthirst_dps, base.bloodthirst_dps);
        close(scent.raging_blow_dps, base.raging_blow_dps);
        close(both.dps + base.dps, drink.dps + scent.dps);
        for r in [drink, scent, both] {
            close(r.enrage_uptime, base.enrage_uptime);
            close(r.generated, base.generated);
            close(r.spent, base.spent);
            close(r.weapon_dps, base.weapon_dps);
        }
    }
}

#[test]
#[cfg_attr(debug_assertions, ignore = "cooldown products for release builds")]
fn blood_buffs_cross_reckless_abandon_and_berserker_boundaries() {
    let extra = [
        (112281, 1),
        (119139, 1),
        (137004, 1),
        (136447, 1),
        (136454, 1),
    ];
    let run = |n| calc(Branch::Slayer, Grid::Five, &extra[..n], phase(100.)).unwrap();
    let base = run(3);
    let r = run(5);
    assert!(r.crushing_blow_dps > base.crushing_blow_dps);
    assert!(r.bloodbath_dps > base.bloodbath_dps);
    assert!(r.bloodthirst_dps > base.bloodthirst_dps);
    assert!(r.raging_blow_dps > base.raging_blow_dps);
    close(r.bloodbath_dot_dps, base.bloodbath_dot_dps);
    close(r.rampage_per_second, base.rampage_per_second);
    close(r.generated, base.generated);
    close(r.berserker.mean_stacks, base.berserker.mean_stacks);
}

#[test]
#[cfg_attr(debug_assertions, ignore = "Execute and Rampage stationary rewards")]
fn executioners_wrath_grants_rage_and_bonuses_only_after_execute() {
    for branch in [Branch::Thane, Branch::Slayer] {
        let run = |h, extra: &[(u32, u8)]| calc(branch, Grid::Five, extra, phase(h)).unwrap();
        let start = run(100., &[]);
        let no_execute = run(100., &[(136453, 1)]);
        close(start.dps, no_execute.dps);
        assert_eq!(start.states, no_execute.states);
        let base = run(15., &[]);
        let active = run(15., &[(136453, 1)]);
        assert!(active.execute_per_second > 0.);
        close(
            active.generated + active.refunded,
            active.spent + active.wasted,
        );
        let average = |r: &RotationRates| r.rampage_dps / r.rampage_per_second;
        let ratio = average(&active) / average(&base);
        assert!(ratio > 1. && ratio <= 1.1 + 1e-10, "{branch:?} {ratio}");
    }
}

#[test]
#[cfg_attr(debug_assertions, ignore = "periodic products for release builds")]
fn bloodborne_boosts_only_ticks_and_preserves_extension_weight() {
    for (effects, h) in [
        (&[(136451, 1)][..], 15.),
        (&[(112281, 1), (119139, 1)][..], 100.),
    ] {
        let run = |extra: &[(u32, u8)]| calc(Branch::Slayer, Grid::Five, extra, phase(h)).unwrap();
        let base = run(effects);
        let mut extra = effects.to_vec();
        extra.push((112270, 1));
        let active = run(&extra);
        let periodic = |r: &RotationRates| r.wounds_dps + r.bloodbath_dot_dps;
        assert!(periodic(&active) > periodic(&base));
        assert!(periodic(&active) <= 1.2 * periodic(&base) + 1e-8);
        close(active.dps - periodic(&active), base.dps - periodic(&base));
        close(
            active.bloodbath_ticks_per_second,
            base.bloodbath_ticks_per_second,
        );
        close(
            active.wounds_effective_ticks_per_second,
            base.wounds_effective_ticks_per_second,
        );
    }
}

#[test]
#[cfg_attr(
    debug_assertions,
    ignore = "conditional periodic rewards for release builds"
)]
fn storm_of_blood_uses_only_available_sources_and_respects_bloodborne() {
    for branch in [Branch::Slayer, Branch::Thane] {
        let run = |e: &[(u32, u8)]| calc(branch, Grid::Five, e, phase(100.)).unwrap();
        let mut active = vec![];
        if branch == Branch::Thane {
            let empty = run(&[(137472, 1)]);
            close(empty.rend_uptime + empty.rend_dps, 0.);
            active.extend([(112205, 1), (117400, 1), (117413, 1)]);
        }
        let base = run(&active);
        active.push((137472, 1));
        let r = run(&active);
        assert!(r.rend_dps > 0. && r.rend_uptime > 0. && r.rend_uptime <= 1. + 1e-8);
        close(r.dps - r.rend_dps, base.dps);
        close(
            r.rend_applications_per_second,
            base.whirlwind_per_second + base.clap_per_second,
        );
        active.push((112270, 1));
        let boosted = run(&active);
        assert!(boosted.rend_dps > r.rend_dps && boosted.rend_dps <= 1.2 * r.rend_dps + 1e-7);
        close(boosted.rend_uptime, r.rend_uptime);
        close(boosted.dps - boosted.rend_dps, base.dps);
    }
    assert!(matches!(
        calc(
            Branch::Slayer,
            Grid::Five,
            &[(137472, 1), (112281, 1)],
            phase(100.)
        ),
        Err(Failure::UnsupportedTalent(137472))
    ));
}

#[test]
#[cfg_attr(
    debug_assertions,
    ignore = "conditional critical bleed for release builds"
)]
fn cold_steel_couples_the_critical_grant_and_bleed_with_bloodborne() {
    for branch in [Branch::Slayer, Branch::Thane] {
        let run = |e: &[(u32, u8)]| calc(branch, Grid::Five, e, phase(15.)).unwrap();
        let base = run(&[(112292, 1)]);
        let no_source = run(&[(112292, 1), (112270, 1)]);
        close(base.dps, no_source.dps);
        close(no_source.gushing_dps + no_source.gushing_per_second, 0.);
        let active = run(&[(112292, 1), (112271, 1)]);
        let boosted = run(&[(112292, 1), (112271, 1), (112270, 1)]);
        assert!(
            active.gushing_per_second > 0.
                && active.gushing_per_second < active.bloodthirst_per_second
        );
        assert!(
            active.gushing_dps > 0. && active.gushing_uptime > 0. && active.gushing_uptime <= 1.
        );
        assert!(active.gushing_uptime <= 6. * active.gushing_per_second + 1e-8);
        close(
            active.gushing_effective_ticks_per_second * 2.,
            active.gushing_uptime,
        );
        close(
            active.generated + active.refunded,
            active.spent + active.wasted,
        );
        close(active.gushing_uptime, boosted.gushing_uptime);
        close(active.gushing_dps * 1.20, boosted.gushing_dps);
        close(
            active.dps - active.gushing_dps,
            boosted.dps - boosted.gushing_dps,
        );
        close(active.generated, boosted.generated);
    }
}
#[test]
fn cold_steel_rejects_unmodeled_cooldown_and_demise_products() {
    for extra in [
        vec![(112271, 1), (112281, 1)],
        vec![(112271, 1), (117411, 1), (112301, 1), (117385, 1)],
    ] {
        assert!(matches!(
            calc(Branch::Slayer, Grid::Five, &extra, phase(100.)),
            Err(Failure::UnsupportedTalent(112271))
        ));
    }
}
