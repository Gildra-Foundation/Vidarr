//! Separate the two Avatar sources by recovering eligible Lightning Strikes
//! from the ordinary and guaranteed bolt counts in the full rotation.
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

const REQUIRED: [u32; 4] = [112285, 117400, 112205, 117382];

fn solve(talents: &[u32]) -> Result<RotationRates, Failure> {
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
    Fury::new(&entries)?.rotation(
        Branch::Thane,
        "pandaren",
        &[item],
        false,
        [&weapon, &weapon],
        Armor::RAID_90,
        Grid::Five,
    )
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
    for id in [112281, 136451, 112271] {
        assert_eq!(
            solve(&[117400, 117402, id]).unwrap_err(),
            Failure::UnsupportedTalent(id)
        );
    }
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
