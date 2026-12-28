//! All 75 entries of each supplied MID profile at fixed buff snapshots.
//! No assumed uptime or rotation DPS. Omnium and item effects stay out.
#[path = "../examples/support/mid.rs"]
#[allow(dead_code)]
mod mid;
use retail_formulas::fury::{
    auto_attacks::{wild::Impact, Active},
    haste::{Timers, Trigger},
};

fn close(a: f64, b: f64) {
    assert!((a - b).abs() <= 1e-10 * b.abs().max(1.), "{a} vs {b}");
}

#[test]
fn full_mid_speed_snapshots_keep_joint_white_crit_and_rage_laws() {
    let rampage = retail_formulas::spell(184367).unwrap();
    let fourth = rampage
        .effects
        .iter()
        .find(|e| e.index == 5)
        .unwrap()
        .delay_ms;
    assert_eq!(fourth, 900);
    for index in 1..=2 {
        let full = mid::speed_profile(index);
        let reduced = mid::unhinged_profile(index);
        assert!(full.omitted.is_empty());
        assert_eq!(full.included.len(), 75);
        let c = full.candidate();
        let base = reduced.candidate();
        let stats = c.build.precombat(c.race, c.items, c.full_plate).unwrap();
        let reference = base
            .build
            .precombat(base.race, base.items, base.full_plate)
            .unwrap();
        close(stats.attack_haste, reference.attack_haste / 1.02);
        let rules = c.build.haste_rules().unwrap();
        let mut count = 0;
        let mut late = 0;
        let mut shortest = 1500.;
        let mut earliest = 10.;
        for stacks in 0..=10 {
            for mask in 0..16 {
                let active = |k| mask & (1 << k) != 0;
                let mut t = Timers::default();
                for _ in 0..stacks {
                    t.advance(3_000_000);
                    rules.grant(&mut t, Trigger::FourthRampageHit).unwrap();
                }
                if active(1) {
                    rules.grant(&mut t, Trigger::BladestormEnd).unwrap();
                }
                if active(2) {
                    rules.grant(&mut t, Trigger::BlowReset).unwrap();
                }
                if active(3) {
                    rules.grant(&mut t, Trigger::WhiteCrit).unwrap();
                }
                let a = t.active(Active {
                    enraged: active(0),
                    berserker_stance: true,
                    ..Default::default()
                });
                let speed = rules.speed(&stats, a, t.buffs()).unwrap();
                let mut general = reference.attack_haste / 1.02 / (1. + 0.02 * f64::from(stacks));
                if active(0) {
                    general /= 1.15;
                }
                if active(1) {
                    general /= 1.15;
                }
                close(speed.attack_haste, general);
                let mut interval = general / 1.03;
                if active(2) {
                    interval /= 1.3;
                }
                if active(3) {
                    interval /= 1.2;
                }
                close(speed.swing_time, interval);
                let autos = c
                    .build
                    .auto_attacks_with_buffs(c.race, &stats, c.weapons, a, t.buffs())
                    .unwrap();
                for (hand, weapon) in [autos.main, autos.off].into_iter().zip(c.weapons) {
                    close(
                        hand.interval_seconds,
                        (weapon.speed * 1000. * interval).round() / 1000.,
                    );
                    earliest = f64::min(earliest, hand.interval_seconds);
                }
                let gcd = (1500. * general).max(750.);
                shortest = f64::min(shortest, gcd);
                late += usize::from(gcd < f64::from(fourth));
                let law = autos.wild(Impact::Both, rules.wild_ready(&t)).unwrap();
                let trigger: f64 = law
                    .edges()
                    .iter()
                    .filter(|e| e.trigger)
                    .map(|e| e.probability)
                    .sum();
                close(
                    trigger,
                    if active(3) {
                        0.
                    } else {
                        1. - (1. - stats.crit).powi(2)
                    },
                );
                let rage: f64 = law
                    .edges()
                    .iter()
                    .map(|e| e.rage.points() * e.probability)
                    .sum();
                close(
                    rage,
                    autos.joint().iter().map(|x| x.rage * x.probability).sum(),
                );
                close(
                    law.damage,
                    autos.joint().iter().map(|x| x.damage * x.probability).sum(),
                );
                count += 1;
            }
        }
        assert_eq!(count, 176);
        assert_eq!(late, [64, 76][index - 1]);
        println!("MID{index} snapshots={count} min_gcd_ms={shortest:.3} min_swing_s={earliest:.3} gcd_below_900_ms={late}");
    }
}
