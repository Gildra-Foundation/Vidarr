//! Odyn's Fury on one target, Live 18428cd. The cast grants rage once,
//! triggers Enrage, and strikes with both weapons twice. Only 385060
//! applies the bleed. The rotation owns deadlines, armor and Bloodborne.
use super::{bloodbath::Bleed, equipped::Precombat, rage::Rage, Fury};
use crate::{critical::CriticalDamage, shared_modifier, spell, Error, Ms, Op, Stats, Value};

const CAST: u32 = 385059;
const HITS: [u32; 4] = [385060, 385061, 385062, 385061];

#[derive(Clone, Copy, Debug, PartialEq)]
pub(super) struct Odyn {
    /// Physical, before armor. Enrage is already active on the first hit.
    pub hits: [f64; 4],
    /// The spell table lists delays. The M70 action executes synchronously.
    pub delay_us: [u64; 4],
    /// One source of periodic physical damage, unaffected by target armor.
    pub bleed: Bleed,
    pub cooldown_ms: Ms,
    pub rage: Rage,
}

impl Fury {
    /// Evaluate once per stat and aura window. Use the window at each impact
    /// and tick, including the final tick when Enrage may have expired.
    pub(super) fn odyn(
        &self,
        race: &str,
        stats: &Precombat,
        dps: [f64; 2],
        recklessness: bool,
        avatar: bool,
    ) -> Result<Odyn, Error> {
        let talent = self.entry(136735).ok_or(Error::Entry)?;
        let parent = spell(talent.talent().spell).ok_or(Error::Entry)?;
        if parent.id != CAST {
            return Err(Error::Entry);
        }
        let cooldown_ms = parent.timing.cooldown_ms.ok_or(Error::Entry)?;
        // 385060 has attribute 265, no haste flag or tick on application,
        // and no EX_COMPUTE_ON_CAST (sc_spell_data.inc:19002,61657).
        let bleed =
            self.periodic_bleed((HITS[0], 1018081), race, stats, dps, recklessness, avatar)?;
        if cooldown_ms.checked_mul(1000).ok_or(Error::Overflow)? <= bleed.duration_us {
            return Err(Error::Entry);
        }
        let grant = talent
            .effects()
            .find(|e| e.effect.index == 5 && e.effect.resource == "rage")
            .ok_or(Error::Entry)?;
        let Value::Number(Op::Resource, base) = grant.evaluate(Stats::default())? else {
            return Err(Error::Entry);
        };
        // Apply warrior_t::resource_gain (9362-9377) once to the parent.
        let rage = Rage::from_points(base * self.rage_rules(recklessness)?.generator_factor)?;

        // sc_warrior.cpp:1080,5379-5389. Enrage is unconditional. The
        // periodic modifier has its own mask and is evaluated by periodic_bleed.
        let mastery = spell(76856)
            .ok_or(Error::Entry)?
            .effects()
            .find(|e| e.effect.index == 1 && HITS.iter().all(|id| e.effect.targets.contains(id)))
            .ok_or(Error::Entry)?;
        let extra = if self.entry(119112).is_some() {
            super::raw(184362, 5)
        } else {
            0.
        };
        let Value::Number(Op::Mastery, bonus) = mastery.evaluate(Stats {
            mastery_points: stats.mastery_points + extra,
            ..Stats::default()
        })?
        else {
            return Err(Error::Entry);
        };
        let critical = if self.race_id(race)? == 3 {
            CriticalDamage::mountain()
        } else {
            CriticalDamage::default()
        };
        let mut crit = stats.crit;
        if recklessness {
            let reck = self.entry(112281).ok_or(Error::Entry)?;
            crit += shared_modifier(&HITS, |hit| {
                reck.effects().find_map(|e| e.critical_chance_delta(hit.id))
            })?;
        }
        let fury = spell(137050).ok_or(Error::Entry)?;
        let mut factor = (1. + stats.damage_versatility)
            * (1. + bonus)
            * critical.expected(crit.min(1.))
            * shared_modifier(&HITS, |hit| {
                fury.effects().find_map(|e| e.amount_factor(hit, false))
            })?;
        if let Some(dual) = self.entry(112240) {
            factor *= shared_modifier(&HITS, |hit| {
                dual.effects().find_map(|e| e.amount_factor(hit, false))
            })?;
        }
        if avatar {
            let buff = self.avatar_buff()?;
            factor *= shared_modifier(&HITS, |hit| {
                buff.effects().find_map(|e| e.amount_factor(hit, false))
            })?;
        }

        // player.cpp:5041-5119, action.cpp:1514-1520,2817-2835. Use
        // the relevant weapon AP and apply the off-hand penalty once.
        let power = self.power_factor();
        let ap = dps.map(|d| (stats.strength * power + (6. * d).trunc() * power).round());
        let mut hits = [0.; 4];
        let mut delay_us = [0; 4];
        for (i, id) in HITS.into_iter().enumerate() {
            let link = talent
                .effects()
                .find(|e| {
                    e.effect.index == i as u16 + 1
                        && e.effect.op == Op::Trigger
                        && e.effect.trigger == id
                })
                .ok_or(Error::Entry)?;
            delay_us[i] = u64::from(link.effect.delay_ms) * 1000;
            let hand = i % 2;
            let hit = spell(id)
                .ok_or(Error::Entry)?
                .effects()
                .find(|e| e.effect.index == 1)
                .ok_or(Error::Entry)?;
            let Value::Number(Op::Damage, amount) = hit.evaluate(Stats {
                effective_ap: ap[hand],
                ..Stats::default()
            })?
            else {
                return Err(Error::Entry);
            };
            hits[i] = amount * [1., 0.5][hand] * factor;
        }
        if !hits.iter().sum::<f64>().is_finite() {
            return Err(Error::Overflow);
        }
        Ok(Odyn {
            hits,
            delay_us,
            bleed,
            cooldown_ms,
            rage,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn close(actual: f64, expected: f64) {
        assert!((actual - expected).abs() < 1e-8, "{actual} vs {expected}");
    }

    #[test]
    fn four_direct_impacts_one_unhasted_tick_source_and_one_grant() {
        let f = Fury::at_level(&[(136735, 1)], 81).unwrap();
        let mut stats = f.precombat("blood_elf", &[], false).unwrap();
        stats.strength = 1000.;
        stats.crit = 0.25;
        stats.mastery_points = 10.;
        let first = f
            .odyn("blood_elf", &stats, [100.15, 75.15], false, false)
            .unwrap();
        assert_eq!(first.cooldown_ms, 45_000);
        assert_eq!(first.delay_us, [100_000, 200_000, 300_000, 400_000]);
        assert_eq!(first.rage.points(), 20.);
        assert_eq!(
            (first.bleed.period_us, first.bleed.duration_us),
            (1_000_000, 4_000_000)
        );
        let direct = 1.82598 * 1.22 * 1.25 * 1.14;
        for (actual, ap) in first.hits.into_iter().zip([1600., 725., 1600., 725.]) {
            close(actual, ap * direct);
        }
        let tick = 1600. * 1.3 * 1.22 * 1.25;
        close(first.bleed.damage[0], tick);
        close(first.bleed.damage[1], tick * 1.14);
        stats.attack_haste = 0.5;
        let faster = f
            .odyn("blood_elf", &stats, [100.15, 75.15], false, false)
            .unwrap();
        assert_eq!(first, faster);
        let swap = f
            .odyn("blood_elf", &stats, [100.15, 120.], false, false)
            .unwrap();
        assert_eq!(first.bleed, swap.bleed);
        assert_eq!(first.hits[0], swap.hits[0]);
        close(swap.hits[1], 860. * direct);
    }

    #[test]
    fn live_hand_power_mastery_crit_cap_and_background_avatar() {
        let f = Fury::new(&[
            (136735, 1),
            (112281, 1),
            (117400, 1),
            (117402, 1),
            (112240, 2),
            (119112, 1),
            (134033, 1),
            // These do not modify Odyn's Fury. Bloodborne belongs to the tick clock.
            (112266, 2),
            (112299, 2),
            (112270, 1),
        ])
        .unwrap();
        let mut stats = f.precombat("dwarf", &[], false).unwrap();
        stats.strength = 1020.;
        stats.damage_versatility = 0.07;
        stats.mastery_points = 10.;
        for reck in [false, true] {
            for avatar in [false, true] {
                for crit in [0.23_f64, 0.95] {
                    stats.crit = crit;
                    let result = f
                        .odyn("dwarf", &stats, [100.15, 90.15], reck, avatar)
                        .unwrap();
                    let chance = (crit + if reck { 0.20 } else { 0. }).min(1.);
                    let base =
                        1.22 * 1.06 * 1.07 * (1. + 1.04 * chance) * if avatar { 1.20 } else { 1. };
                    // round((1020 + trunc(6 * dps)) * 1.03) on each hand.
                    let direct = 1.82598 * base * (1. + 0.014 * (10. + 15.));
                    for (actual, ap) in result.hits.into_iter().zip([1669., 803.5, 1669., 803.5]) {
                        close(actual, ap * direct);
                    }
                    close(result.bleed.damage[0], 1669. * 1.3 * base);
                    close(result.bleed.damage[1], 1669. * 1.3 * base * 1.35);
                    assert_eq!(result.rage.points(), if reck { 30. } else { 20. });
                }
            }
        }
    }

    #[test]
    fn reject_missing_talents_and_invalid_dual_wield_inputs() {
        let f = Fury::new(&[(136735, 1)]).unwrap();
        let stats = f.precombat("pandaren", &[], false).unwrap();
        let empty = Fury::new(&[]).unwrap();
        for (build, reck, avatar) in [(&empty, false, false), (&f, true, false), (&f, false, true)]
        {
            assert_eq!(
                build.odyn("pandaren", &stats, [100.; 2], reck, avatar),
                Err(Error::Entry)
            );
        }
        for dps in [[100., 0.], [f64::NAN, 90.], [-1., 80.]] {
            assert_eq!(
                f.odyn("pandaren", &stats, dps, false, false),
                Err(Error::Stats)
            );
        }
    }
}
