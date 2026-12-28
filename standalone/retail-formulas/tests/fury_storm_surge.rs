//! Full single-target balances with and without Storm Surge. No other timer
//! modifies Avatar, and Crashing Thunder makes both Thunder casts free.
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

const REQUIRED: [u32; 3] = [112205, 117400, 112285];
const MH: Weapon = Weapon {
    min: 300.,
    max: 420.,
    speed: 3.6,
    dps: 100.,
};
const OH: Weapon = Weapon {
    min: 270.,
    max: 378.,
    speed: 3.6,
    dps: 90.,
};

fn gear(haste: f64) -> ItemStats {
    ItemStats {
        strength: 1300.,
        ratings: [0., 4400. * haste, 0., 0.],
        ..Default::default()
    }
}

fn solve(talents: &[u32], haste: f64) -> Result<RotationRates, Failure> {
    let mut entries = vec![(112261, 1), (112265, 1), (112277, 1)];
    entries.extend(talents.iter().map(|&id| (id, 1)));
    Fury::new(&entries)?.rotation(
        Branch::Thane,
        "pandaren",
        &[gear(haste)],
        false,
        [&MH, &OH],
        Armor::RAID_90,
        Grid::Five,
    )
}

#[test]
fn surge_requires_clap_lightning_and_manual_avatar() {
    for missing in REQUIRED {
        let mut ids = REQUIRED.to_vec();
        ids.retain(|&id| id != missing);
        ids.push(136070);
        assert_eq!(
            solve(&ids, 0.).unwrap_err(),
            Failure::UnsupportedTalent(136070)
        );
    }
}

fn close(a: f64, b: f64) {
    assert!((a - b).abs() < 1e-8, "{a} vs {b}");
}

fn check(r: &RotationRates, haste: f64, surge: bool, blast: bool) {
    assert!(r.residual < 1e-10);
    assert!((0. ..=1.).contains(&r.enrage_uptime));
    assert!((0. ..=1.).contains(&r.idle_fraction));
    assert!((0. ..=r.idle_fraction).contains(&r.thunder_wait_rounding));
    let gcd = (1_500_000. / (1. + haste)).round() / 1e6;
    let period = 1. / r.avatar_per_second;
    // Avatar is ready at 90 s, then applied at the next decision. A Thane
    // with no filler can wait at most two GCDs for Bloodthirst.
    assert!(period >= 90. - 1e-8 && period < 90. + 2. * gcd);
    close(period * r.avatar_uptime, 20.);
    close(r.generated + r.refunded, r.spent + r.wasted);
    close(r.spent, 80. * r.rampage_per_second);
    let thunder = r.clap_per_second + r.blast_per_second;
    let actions =
        thunder + r.bloodthirst_per_second + r.raging_blow_per_second + r.rampage_per_second;
    close(actions * gcd + r.idle_fraction, 1.);
    close(
        r.dps,
        r.weapon_dps
            + r.bloodthirst_dps
            + r.raging_blow_dps
            + r.rampage_dps
            + r.clap_dps
            + r.blast_dps
            + r.lightning_dps,
    );

    // Live 18428cd sc_warrior.cpp:1160–1166,3960,4095. Avatar #10
    // (1193929) doubles progress on one shared four-GCD recovery.
    let available = if surge { 1. + r.avatar_uptime } else { 1. };
    assert!(thunder * 4. * gcd <= available + 1e-6);
    // Only the two boundaries of an Avatar window can push the remaining
    // work off the one-third GCD grid. Each can delay at most one cast.
    if surge {
        assert!(r.thunder_wait_rounding <= 2. * r.avatar_per_second * gcd / 3.);
    } else {
        assert_eq!(r.thunder_wait_rounding, 0.);
    }
    // Lightning Strikes #1/#2. Flashing Skies contributes one guaranteed
    // bolt per Blast, in addition to the one ordinary chance per parent.
    let parents = thunder + r.raging_blow_per_second;
    let p = (r.lightning_per_second - r.blast_per_second) / parents;
    assert!(0.25 < p && p < 0.25 * 1.30);
    if blast {
        assert!(r.blast_per_second > 0. && r.clap_per_second > 0.);
        assert!(r.blast_uptime > 0. && r.blast_uptime < 1.);
        close(r.blast_granted_per_second, 0.35 * r.bloodthirst_per_second);
        close(
            r.blast_granted_per_second,
            r.blast_per_second + r.blast_expired_per_second + r.blast_wasted_per_second,
        );
        // Recover the conditional fraction of Blasts under Avatar from
        // their bolts. Global Avatar uptime would assume independence.
        let bolts = r.blast_lightning_per_second / r.blast_per_second;
        let active = (bolts - 1.25) / (0.25 * 0.30);
        assert!(0. < active && active < 1.);
        // 435222 #1, Fury #1, Crashing Thunder #2/#4, 5% crit. Avatar
        // #1/#9 affect only the active fraction. The remaining uncertainty
        // is the conditional Enrage bonus (8 mastery points, 76856 #1).
        let ap = Fury::new(&[])
            .unwrap()
            .precombat("pandaren", &[gear(haste)], false)
            .unwrap()
            .attack_power;
        let normal = (ap + 6. * MH.dps) * 2.34295 * 1.22 * 1.05 * 1.10 * 1.05;
        let avatar = if surge { 1.20 * 1.50 } else { 1.20 };
        let lower = normal * (1. + active * (avatar - 1.));
        let hit = r.blast_dps / r.blast_per_second;
        assert!((lower..=lower * (1. + 8. * 0.014)).contains(&hit));
    } else {
        close(r.blast_per_second + r.blast_uptime + r.blast_dps, 0.);
    }
}

fn compare(blast: bool, haste: f64) {
    let mut talents = REQUIRED.to_vec();
    talents.push(117413);
    if blast {
        talents.extend([117382, 117394]);
    }
    let plain = solve(&talents, haste).unwrap();
    talents.push(136070);
    let surge = solve(&talents, haste).unwrap();
    check(&plain, haste, false, blast);
    check(&surge, haste, true, blast);
    if haste > 0. {
        assert!(surge.thunder_wait_rounding > 0.);
    }
    let casts = |r: &RotationRates| r.clap_per_second + r.blast_per_second;
    assert!(casts(&surge) > casts(&plain));
    assert!(surge.clap_dps / surge.clap_per_second > plain.clap_dps / plain.clap_per_second);
    assert!(surge.clap_dps + surge.blast_dps > plain.clap_dps + plain.blast_dps);
    assert!(surge.dps > plain.dps);
}

#[test]
fn clap_alone_benefits_from_faster_recovery_and_damage() {
    compare(false, 0.);
}

#[test]
#[cfg_attr(
    debug_assertions,
    ignore = "periodic Thunder Blast balances for release builds"
)]
fn blast_shares_recovery_across_a_partial_avatar_window() {
    // At 14% haste Avatar ends at 15.2 GCDs, between two thirds-of-GCD
    // boundaries used by the non-Surge control.
    compare(true, 0.14);
}
