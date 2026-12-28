//! Infer how many Blasts landed during Avatar from the independent proc
//! reward, then compare with the extension count and the aura's duration.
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
    let gear = ItemStats {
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
        &[gear],
        false,
        [&weapon, &weapon],
        Armor::RAID_90,
        Grid::Five,
    )
}

#[test]
fn capacitance_requires_manual_avatar_lightning_clap_and_blast_in_any_order() {
    for missing in REQUIRED {
        let mut ids = REQUIRED.to_vec();
        ids.retain(|&id| id != missing);
        ids.push(136068);
        for _ in 0..2 {
            assert_eq!(
                solve(&ids).unwrap_err(),
                Failure::UnsupportedTalent(136068),
                "missing {missing}"
            );
            ids.reverse();
        }
    }
}

fn close(a: f64, b: f64) {
    assert!((a - b).abs() < 1e-8, "{a} vs {b}");
}

fn check(r: &RotationRates, surge: bool, flashing: bool, capacitance: bool) {
    assert!(r.residual < 1e-10);
    assert!(r.avatar_uptime > 0. && r.avatar_uptime < 1.);
    assert!(r.blast_per_second > 0. && r.clap_per_second > 0.);
    assert!((0. ..=r.idle_fraction).contains(&r.thunder_wait_rounding));
    let period = 1. / r.avatar_per_second;
    assert!(period >= 90. - 1e-8 && period < 93.);
    close(r.generated + r.refunded, r.spent + r.wasted);
    close(r.spent, 80. * r.rampage_per_second);
    close(r.blast_granted_per_second, 0.35 * r.bloodthirst_per_second);
    close(
        r.blast_granted_per_second,
        r.blast_per_second + r.blast_wasted_per_second + r.blast_expired_per_second,
    );

    // Live 18428cd sc_warrior.cpp:4026–4045. One normal Lightning Strike
    // attempt at 25% (32.5% under Avatar) plus the optional guaranteed bolt.
    // The attempt is made before the extension. Neither bolt extends Avatar.
    let ordinary = r.blast_lightning_per_second - f64::from(flashing) * r.blast_per_second;
    let active_blasts = (ordinary - 0.25 * r.blast_per_second) / (0.25 * 0.30);
    assert!(active_blasts > 0. && active_blasts < r.blast_per_second);
    let extensions = if capacitance { active_blasts } else { 0. };
    close(r.avatar_extensions_per_second, extensions);
    // 107574 lasts 20 s. 1270724 #1 adds 2000 ms once per active Blast.
    close(r.avatar_uptime, 20. * r.avatar_per_second + 2. * extensions);
    // With no haste even an immediately available first Blast cannot
    // sustain Avatar until its next manual use. At spacing d, Blast k
    // needs (k-1) * (d-2) < 20, as expiry at equality is too late.
    let max_extensions = if surge { 20. } else { 5. };
    assert!(extensions * period <= max_extensions);
    let thunder = r.clap_per_second + r.blast_per_second;
    let progress = if surge { 1. + r.avatar_uptime } else { 1. };
    assert!(6. * thunder <= progress + 1e-8);
}

#[test]
#[cfg_attr(
    debug_assertions,
    ignore = "joint Avatar and Thunder Blast balances for release builds"
)]
fn extensions_match_blast_lightning_with_and_without_storm_surge() {
    let mut ids = REQUIRED.to_vec();
    ids.extend([117413, 136070, 117394]); // Crashing Thunder, Storm Surge, Flashing Skies
    let plain = solve(&ids).unwrap();
    check(&plain, true, true, false);
    ids.push(136068);
    let extended = solve(&ids).unwrap();
    check(&extended, true, true, true);
    assert!(extended.avatar_uptime > plain.avatar_uptime);
    assert!(extended.dps > plain.dps);
    // The parent and buff are coupled. Multiplying their marginal rates
    // would lose both the cooldown change and extensions near expiry.
    let independent = extended.blast_per_second * extended.avatar_uptime;
    assert!((extended.avatar_extensions_per_second - independent).abs() > 1e-8);

    ids.retain(|&id| id != 136070 && id != 117394);
    let normal_timer = solve(&ids).unwrap();
    check(&normal_timer, false, false, true);
    assert_eq!(normal_timer.thunder_wait_rounding, 0.);
}
