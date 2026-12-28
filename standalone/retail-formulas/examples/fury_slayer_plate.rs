//! Frozen M70 single-target controls. Both sets of plate use the same
//! MID1 Pandaren, with static contributions only, no set bonuses or runes.
//! Usage: fury_slayer_plate [workers] [ms|queue|ms-queue|response|berserk|async|mean|distributed]. No result files are inputs.
#[allow(dead_code)]
#[path = "support/mid.rs"]
mod mid;
#[path = "support/timing.rs"]
mod timing;
use retail_formulas::{
    fury::{equipped::ItemStats, rotation::hybrid::Horizon},
    stock::Weapon,
};
const N: usize = 16_384;
const SECONDS: u64 = 150;

// Static M70 18428cd metadata for 249277 (289) and 251117 (299).
// Only the mean is used by white hit expectations. Abilities use DPS.
const WEAPONS: [Weapon; 2] = [
    Weapon {
        min: 335.5,
        max: 335.5,
        speed: 3.6,
        dps: 93.32467651367188,
    },
    Weapon {
        min: 368.5,
        max: 368.5,
        speed: 3.6,
        dps: 102.43816375732422,
    },
];

fn items(profile: &str, extra: bool) -> ItemStats {
    // Same weapon pair and no weapon enchants in all three controls.
    let mut result = ItemStats {
        strength: 124. + 136.,
        ratings: [65. + 16., 16. + 121., 116. + 68., 0.],
        ..ItemStats::default()
    };
    let mut used = std::collections::BTreeSet::new();
    for row in include_str!("../tests/equipped_items.csv").lines().skip(1) {
        let t = row.splitn(15, ',').collect::<Vec<_>>();
        let plate = t[4] == "1";
        if t[0] != profile || !(plate || extra && matches!(t[1], "neck" | "back")) {
            continue;
        }
        assert!(used.insert(t[1]));
        let stat = |i: usize| t[i].parse::<f64>().unwrap();
        result.strength += stat(7);
        for (i, v) in result.ratings.iter_mut().enumerate() {
            *v += stat(8 + i);
        }
        result.armor += stat(12);
        result.bonus_armor += stat(13);
    }
    assert_eq!(used.len(), 8 + 2 * usize::from(extra));
    if profile == "MID2" {
        // Jade control uses an empty helmet socket and no active enchant.
        result.strength -= 23.;
    }
    result
}

fn main() {
    let mut args = std::env::args().skip(1);
    let workers = args.next().map_or(4, |s| s.parse().unwrap());
    let timing = args.next();
    assert!(args.next().is_none());
    let p = mid::speed_profile(1);
    let common = p.candidate();
    assert_eq!(common.race, "pandaren");
    assert!(p.omitted.is_empty() && p.omnium.is_empty() && common.full_plate);
    print!("case,extra,main,seconds,seed,groups,strength,armor,crit,haste,mastery,vers,dps,se,gain_pct,gain_se_pp,rampages,odyn_casts,odyn_dps");
    #[cfg(feature = "slayer-audit")]
    print!(",auto,rampage,rb,blood,execute,whirlwind,charge,odyn_mh,odyn_oh,odyn_dot,odyn_ticks,rage,reck,wild,berserk,slayer,reap,blade,bolt,gushing,rend,wounds,bath_dot");
    println!();
    for (name, profile, extra, seed) in [
        ("plate", "MID1", false, 490019),
        ("plate", "MID1", true, 490031),
        ("jade", "MID2", false, 490037),
    ] {
        let gear = [items(profile, extra)];
        let stats = common.build.precombat(common.race, &gear, true).unwrap();
        let [crit, haste, mastery, vers] = gear[0].ratings;
        let inputs = [0, 1].map(|i| {
            let mut c = common;
            c.items = &gear;
            c.weapons = [&WEAPONS[i], &WEAPONS[1 - i]];
            c
        });
        let mut models = Horizon::prepare_slayer_variable_charge(&inputs, workers).unwrap();
        timing::apply(&mut models, timing.as_deref());
        let (rows, gains) =
            Horizon::compare(&models, 1_000_000 * SECONDS, seed, N, workers).unwrap();
        for (i, r) in rows.iter().enumerate() {
            let (gain, se) = if i == 0 {
                (0., 0.)
            } else {
                (gains[0].percent, gains[0].standard_error_pp)
            };
            print!("{name},{},{i},{SECONDS},{seed},{N},{},{},{crit},{haste},{mastery},{vers},{},{},{gain},{se},{},{},{}",u8::from(extra),stats.strength,stats.armor,r.dps,r.standard_error,r.rampage_casts,r.odyn_casts,r.odyn_dps);
            #[cfg(feature = "slayer-audit")]
            {
                let a = r.slayer_audit;
                let t = SECONDS as f64;
                let direct = [
                    a.white / t,
                    a.rampage / t,
                    a.blow / t,
                    a.blood / t + r.unhinged_dps,
                    a.execute / t + r.executioner_bonus_dps,
                    a.whirlwind / t,
                    a.charge / t,
                ];
                let other = [
                    r.slayer_dps,
                    r.reap_dps,
                    r.bladestorm_dps,
                    r.bolt_dps,
                    r.gushing_dps,
                    r.rend_dps,
                    r.wounds_dps,
                    r.bloodbath_dot_dps,
                ];
                let odyn = [
                    a.odyn_mh / t,
                    a.odyn_oh / t,
                    r.odyn_dps - (a.odyn_mh + a.odyn_oh) / t,
                ];
                let totals = [
                    a.odyn_ticks,
                    a.rage,
                    100. * r.reck_seconds / t,
                    100. * a.wild / t,
                    100. * a.berserk / t,
                ];
                assert!(
                    (direct.iter().chain(&other).sum::<f64>() + r.odyn_dps - r.dps).abs() < 1e-6
                );
                for value in direct.iter().chain(&odyn).chain(&totals).chain(&other) {
                    assert!(value.is_finite() && *value >= -1e-7);
                    print!(",{value}");
                }
            }
            println!();
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[cfg(feature = "slayer-audit")]
    #[test]
    fn exact_and_sampled_rewards_partition_the_opening() {
        use retail_formulas::fury::rotation::hybrid::Pull;
        let p = mid::speed_profile(1);
        for off_hand_us in [0, 50_000] {
            let pull = Pull {
                charge: true,
                off_hand_us,
            };
            let models = Horizon::prepare_slayer_variable_pull(&[p.candidate()], pull, 1).unwrap();
            let us = 900_000;
            let exact = models[0].exact(us, 5000).unwrap();
            let (rows, _) = Horizon::compare(&models, us, 50003, 64, 2).unwrap();
            for r in [exact, rows[0]] {
                let a = r.slayer_audit;
                assert!(a.charge > 0. && a.white > 0. && a.rampage > 0. && a.rage > 0.);
                assert!(
                    (r.dps - r.slayer_dps - (a.charge + a.white + a.rampage) / 0.9).abs() < 1e-6
                );
                assert!((a.swings - 2.).abs() < 1e-9);
                assert!(a.wild >= 0. && a.wild <= 0.9 + 1e-9);
                assert!((r.reck_seconds - 0.9).abs() < 1e-9);
            }
        }
    }

    #[test]
    fn plate_only_controls_keep_the_two_unenchanted_weapon_stats() {
        for (profile, extra, base, armor, ratings) in [
            ("MID1", false, 1194., 1833., [368., 684., 418., 56.]),
            ("MID1", true, 1264., 1892., [418., 741., 752., 56.]),
            ("MID2", false, 1635., 2518., [652., 457., 679., 0.]),
        ] {
            let gear = items(profile, extra);
            assert_eq!(gear.strength, base);
            assert_eq!(gear.armor + gear.bonus_armor, armor);
            assert_eq!(gear.ratings, ratings);
        }
    }
}
