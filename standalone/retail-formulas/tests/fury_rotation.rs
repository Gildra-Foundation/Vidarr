use retail_formulas::{
    armor::Armor,
    fury::{
        analytical::Failure,
        equipped::ItemStats,
        priority::Branch,
        rotation::{Grid, RotationRates},
        Fury,
    },
    stock::Weapon,
};

fn calc(
    branch: Branch,
    grid: Grid,
    extra: &[(u32, u8)],
    armor: Armor,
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
    let stats = ItemStats {
        strength: 1300.,
        ratings: [600., 1000., 1000., 100.],
        ..Default::default()
    };
    build.rotation(branch, "pandaren", &[stats], false, [&mh, &oh], armor, grid)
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
fn no_silent_fallback_for_missing_recklessness() {
    assert_eq!(
        calc(Branch::Slayer, Grid::Five, &[(112281, 1)], Armor::RAID_90).unwrap_err(),
        Failure::UnsupportedTalent(112281)
    );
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
