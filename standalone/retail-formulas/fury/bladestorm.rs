//! Single-target Fury Bladestorm, Live 18428cd. The cast fixes the end
//! time. Each impact uses the current aura window for both direct attacks.
use super::{equipped::Precombat, rage::Rage, raw, Fury};
use crate::{
    critical::CriticalDamage, shared_modifier, spell, Error, Lifetime, Ms, Op, Stats, Value,
};

const HITS: [u32; 2] = [50622, 95738];

#[derive(Clone, Copy, Debug, Default)]
pub struct BladestormState {
    pub enraged: bool,
    pub recklessness: bool,
    /// Stacks immediately before the main hand strikes.
    pub overwhelmed: u8,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Bladestorm {
    pub spell_id: u32,
    /// One tick, [main, off], including crit expectation before armor.
    pub damage: [f64; 2],
    /// Grant once per main-hand strike, before capping.
    pub rage: Rage,
    pub overwhelmed_after: u8,
    pub cooldown_ms: Ms,
    pub demise_duration_ms: Ms,
    pub demise_cap: u8,
    base_period_ms: Ms,
    intervals: u8,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Schedule {
    /// Re-evaluate at each tick before its triggered attacks (action.cpp:2032,
    /// 2796–2799, dot.cpp:817–822). The parent is not channeled.
    pub period_us: u64,
    /// Read once at cast. The last pair lands here even on a partial tick.
    pub duration_us: u64,
    /// Pairs at constant haste and Demise stacks, including both endpoints.
    pub ticks: u8,
}

impl Bladestorm {
    /// M70 sc_warrior.cpp:3236–3240,3277–3300. The hasted period is
    /// already rounded to milliseconds. The Demise ratio then truncates
    /// (timespan.hpp:132). Multiply that period by the new interval count.
    pub(super) fn schedule_at(mut self, stacks: u8, haste: f64) -> Result<Schedule, Error> {
        // The driver validates a one-second base period in bladestorm_base.
        let ms = (1000. * haste).round();
        if !(1. ..=f64::from(u32::MAX)).contains(&ms) {
            return Err(Error::Stats);
        }
        self.base_period_ms = ms as u64;
        self.schedule(stacks)
    }

    pub fn schedule(self, stacks: u8) -> Result<Schedule, Error> {
        if stacks > self.demise_cap {
            return Err(Error::Stats);
        }
        let count = self.intervals.checked_add(stacks).ok_or(Error::Overflow)?;
        let ratio = f64::from(self.intervals) / f64::from(count);
        let period_ms = (self.base_period_ms as f64 * ratio) as u64;
        if period_ms == 0 {
            return Err(Error::Stats);
        }
        let period_us = period_ms.checked_mul(1000).ok_or(Error::Overflow)?;
        Ok(Schedule {
            period_us,
            duration_us: period_us
                .checked_mul(u64::from(count))
                .ok_or(Error::Overflow)?,
            ticks: count.checked_add(1).ok_or(Error::Overflow)?,
        })
    }
}

impl Fury {
    /// Supply current strength, attack power and attack haste, including buffs.
    /// Both hands connect when equipped. A zero off-hand DPS means empty.
    pub fn bladestorm(
        &self,
        stats: &Precombat,
        weapon_dps: [f64; 2],
        critical: CriticalDamage,
        state: BladestormState,
    ) -> Result<Bladestorm, Error> {
        let mut tick = self.bladestorm_base(stats, weapon_dps, critical, state)?;
        let factor = self.cyclone();
        for hit in &mut tick.damage {
            *hit *= factor;
        }
        if !tick.damage.iter().sum::<f64>().is_finite() {
            return Err(Error::Overflow);
        }
        Ok(tick)
    }

    /// Culling Cyclone divides its bonus by the number of active targets.
    /// This solver admits a single target only.
    pub(super) fn cyclone(&self) -> f64 {
        1. + self.raw(117383, 1) / 100.
    }

    pub(super) fn bladestorm_base(
        &self,
        stats: &Precombat,
        weapon_dps: [f64; 2],
        critical: CriticalDamage,
        state: BladestormState,
    ) -> Result<Bladestorm, Error> {
        if weapon_dps[0] == 0.
            || weapon_dps
                .into_iter()
                .chain([
                    stats.strength,
                    stats.attack_power,
                    stats.mastery_points,
                    stats.crit,
                    stats.damage_versatility,
                ])
                .any(|x| !x.is_finite() || x < 0.)
        {
            return Err(Error::Stats);
        }
        let has = |id| self.entry(id).is_some();
        let base = self.entry(112284).ok_or(Error::Entry)?;
        if base.talent().spell != 227847 {
            return Err(Error::Entry);
        }
        let mut factor = 1. + stats.damage_versatility;
        let spell_id = if let Some(t) = self.entry(117417) {
            if self.raw(117417, 3) != 446035. {
                return Err(Error::Entry);
            }
            factor *= shared_modifier(&HITS, |hit| {
                t.effects().find_map(|e| e.amount_factor(hit, false))
            })?;
            446035
        } else {
            base.talent().spell
        };
        let cast = spell(spell_id).ok_or(Error::Entry)?;
        let cooldown_ms = cast.timing.cooldown_ms.ok_or(Error::Entry)?;
        let charges = cast.timing.charges.ok_or(Error::Entry)?;
        let link = cast
            .effects()
            .find(|e| {
                e.effect.index == 1 && e.effect.op == Op::ProcLink && e.effect.trigger == HITS[0]
            })
            .ok_or(Error::Entry)?;
        let main = spell(HITS[0]).ok_or(Error::Entry)?;
        if charges.count != 1
            || charges.recharge_ms != cooldown_ms
            || !main.effects().any(|e| {
                e.effect.index == 2 && e.effect.op == Op::Trigger && e.effect.trigger == HITS[1]
            })
        {
            return Err(Error::Entry);
        }

        // action.cpp:865 applies Fury's flat duration delta before haste.
        // Both parents have flags 173 and 273 (sc_spell_data.inc:9044,24085).
        // The script uses the resulting seconds as a count of 1 s intervals.
        let fury = spell(137050).ok_or(Error::Entry)?;
        let delta = fury
            .effects()
            .find(|e| {
                e.effect.index == 8
                    && e.effect.op == Op::Flat
                    && e.effect.targets.contains(&spell_id)
            })
            .ok_or(Error::Entry)?;
        let Some(Lifetime::Finite(ms)) = cast.timing.duration else {
            return Err(Error::Entry);
        };
        let intervals = (ms as f64 + delta.raw()) / 1000.;
        if link.effect.period != 1. || !(1. ..=255.).contains(&intervals) || intervals.fract() != 0.
        {
            return Err(Error::Entry);
        }
        let base_period_ms = (link.effect.period * 1000. * stats.attack_haste).round();
        if !(1. ..=f64::from(u32::MAX)).contains(&base_period_ms) {
            return Err(Error::Stats);
        }
        let (demise_duration_ms, demise_cap) = if has(117385) && has(112301) {
            let demise = spell(445606).ok_or(Error::Entry)?;
            let Some(Lifetime::Finite(duration)) = demise.timing.duration else {
                return Err(Error::Entry);
            };
            let cap =
                u8::try_from(demise.max_stacks.ok_or(Error::Entry)?).map_err(|_| Error::Entry)?;
            (duration, cap)
        } else {
            (0, 0)
        };

        // sc_warrior.cpp:3182–3206,9362–9377. Only 50622 energizes.
        let grant = main
            .effects()
            .find(|e| e.effect.index == 3 && e.effect.resource == "rage")
            .ok_or(Error::Entry)?;
        let Value::Number(Op::Resource, points) = grant.evaluate(Stats::default())? else {
            return Err(Error::Entry);
        };
        let rage =
            Rage::from_points(points * self.rage_rules(state.recklessness)?.generator_factor)?;
        factor *= shared_modifier(&HITS, |hit| {
            fury.effects().find_map(|e| e.amount_factor(hit, false))
        })?;
        let dual = weapon_dps[1] > 0.;
        if let Some(t) = self.entry(112240).filter(|_| dual) {
            factor *= shared_modifier(&HITS, |hit| {
                t.effects().find_map(|e| e.amount_factor(hit, false))
            })?;
        }
        if state.enraged {
            let effect = spell(76856)
                .ok_or(Error::Entry)?
                .effects()
                .find(|e| {
                    e.effect.index == 1 && HITS.iter().all(|id| e.effect.targets.contains(id))
                })
                .ok_or(Error::Entry)?;
            let extra = if has(119112) { raw(184362, 5) } else { 0. };
            let Value::Number(Op::Mastery, bonus) = effect.evaluate(Stats {
                mastery_points: stats.mastery_points + extra,
                ..Stats::default()
            })?
            else {
                return Err(Error::Entry);
            };
            factor *= 1. + bonus;
        }
        let mut crit = stats.crit;
        if state.recklessness {
            let reck = self.entry(112281).ok_or(Error::Entry)?;
            crit += shared_modifier(&HITS, |hit| {
                reck.effects().find_map(|e| e.critical_chance_delta(hit.id))
            })?;
        }
        factor *= critical.expected(crit.min(1.));

        // sc_warrior.cpp:3213–3215,3334–3338. Overwhelming Blades
        // applies after main-hand damage, before the off-hand snapshot.
        let mut overwhelmed_after = state.overwhelmed;
        let mut per_stack = 0.;
        let adds_stack = has(117407);
        if state.overwhelmed != 0 || adds_stack {
            if !has(117411) {
                return Err(Error::Entry);
            }
            let debuff = spell(445836).ok_or(Error::Entry)?;
            let cap =
                u8::try_from(debuff.max_stacks.ok_or(Error::Entry)?).map_err(|_| Error::Entry)?;
            if state.overwhelmed > cap {
                return Err(Error::Stats);
            }
            if adds_stack && state.overwhelmed < cap {
                overwhelmed_after += 1;
            }
            per_stack = shared_modifier(&HITS, |hit| {
                debuff
                    .effects()
                    .find(|e| e.effect.index == 1 && e.effect.targets.contains(&hit.id))
                    .map(|e| e.raw() / 100.)
            })?;
        }
        let power = self.power_factor();
        let base_ap = if has(134033) {
            stats.strength
        } else {
            stats.attack_power
        };
        let mut damage = [0.; 2];
        for (i, id) in HITS.into_iter().enumerate() {
            if i == 1 && !dual {
                continue;
            }
            let ap = (base_ap * power + (6. * weapon_dps[i]).trunc() * power).round();
            if !ap.is_finite() {
                return Err(Error::Overflow);
            }
            let hit = spell(id)
                .ok_or(Error::Entry)?
                .effects()
                .find(|e| e.effect.index == 1)
                .ok_or(Error::Entry)?;
            let Value::Number(Op::Damage, amount) = hit.evaluate(Stats {
                effective_ap: ap,
                ..Stats::default()
            })?
            else {
                return Err(Error::Entry);
            };
            let count = [state.overwhelmed, overwhelmed_after][i];
            damage[i] = amount * [1., 0.5][i] * factor * (1. + f64::from(count) * per_stack);
        }
        if !damage.iter().sum::<f64>().is_finite() {
            return Err(Error::Overflow);
        }
        Ok(Bladestorm {
            spell_id,
            damage,
            rage,
            overwhelmed_after,
            cooldown_ms,
            demise_duration_ms,
            demise_cap,
            base_period_ms: base_period_ms as Ms,
            intervals: intervals as u8,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const DPS: [f64; 2] = [100.15, 75.15];

    fn inputs(f: &Fury) -> Precombat {
        let mut stats = f.precombat("pandaren", &[], false).unwrap();
        stats.strength = 1000.;
        stats.attack_power = 1000.;
        stats.crit = 0.25;
        stats.mastery_points = 10.;
        stats.attack_haste = 1.;
        stats.damage_versatility = 0.;
        stats
    }

    fn close(actual: f64, expected: f64) {
        assert!((actual - expected).abs() < 1e-8, "{actual} vs {expected}");
    }

    #[test]
    fn four_intervals_five_pairs_and_one_grant_per_pair() {
        let f = Fury::new(&[(112284, 1)]).unwrap();
        let stats = inputs(&f);
        let b = f
            .bladestorm(
                &stats,
                DPS,
                CriticalDamage::default(),
                BladestormState::default(),
            )
            .unwrap();
        assert_eq!((b.spell_id, b.cooldown_ms), (227847, 90_000));
        assert_eq!((b.demise_duration_ms, b.demise_cap), (0, 0));
        assert_eq!(
            b.schedule(0).unwrap(),
            Schedule {
                period_us: 1_000_000,
                duration_us: 4_000_000,
                ticks: 5,
            }
        );
        assert_eq!(b.schedule(1), Err(Error::Stats));
        let direct = 2.71635 * 1.22 * 1.25;
        close(b.damage[0], 1600. * direct);
        close(b.damage[1], 1450. * 0.5 * direct);
        assert_eq!(b.rage.points(), 5.);
        let solo = f
            .bladestorm(
                &stats,
                [100.15, 0.],
                CriticalDamage::default(),
                BladestormState::default(),
            )
            .unwrap();
        assert_eq!(solo.damage, [b.damage[0], 0.]);
        assert_eq!(solo.rage, b.rage);
    }

    #[test]
    fn demise_truncates_after_haste_and_onslaught_does_not_add_a_stack() {
        let f = Fury::new(&[
            (112284, 1),
            (112301, 1),
            (117385, 1),
            (117417, 1),
            (117411, 1),
        ])
        .unwrap();
        let mut stats = inputs(&f);
        stats.attack_haste = 0.8246;
        let b = f
            .bladestorm(
                &stats,
                DPS,
                CriticalDamage::default(),
                BladestormState {
                    overwhelmed: 1,
                    ..BladestormState::default()
                },
            )
            .unwrap();
        assert_eq!(
            (b.spell_id, b.demise_duration_ms, b.demise_cap),
            (446035, 60_000, 3)
        );
        assert_eq!(b.overwhelmed_after, 1);
        let direct = 2.71635 * 1.22 * 1.25 * 1.2 * 1.01;
        close(b.damage[0], 1600. * direct);
        close(b.damage[1], 725. * direct);
        for (k, ms) in [(0, 825), (1, 660), (2, 550), (3, 471)] {
            assert_eq!(
                b.schedule(k).unwrap(),
                Schedule {
                    period_us: ms * 1000,
                    duration_us: ms * 1000 * u64::from(4 + k),
                    ticks: 5 + k,
                }
            );
        }
        assert_eq!(b.schedule(4), Err(Error::Stats));
    }

    #[test]
    fn main_hand_adds_overwhelmed_before_off_hand_and_recklessness_boosts_one_grant() {
        let f = Fury::new(&[
            (112284, 1),
            (112281, 1),
            (112240, 2),
            (134033, 1),
            (119112, 1),
            (117411, 1),
            (117407, 1),
            (117383, 1),
        ])
        .unwrap();
        let mut stats = inputs(&f);
        stats.damage_versatility = 0.10;
        let cast = |overwhelmed| {
            f.bladestorm(
                &stats,
                DPS,
                CriticalDamage::default(),
                BladestormState {
                    enraged: true,
                    recklessness: true,
                    overwhelmed,
                },
            )
        };
        let b = cast(2).unwrap();
        assert_eq!(b.overwhelmed_after, 3);
        assert_eq!(b.rage.points(), 7.5);
        // AP, Fury, dual wield, Cyclone, mastery, crit, versatility.
        let direct = 2.71635 * 1.22 * 1.06 * 1.20 * 1.35 * 1.45 * 1.10;
        close(b.damage[0], 1648. * direct * 1.02);
        close(b.damage[1], 1494. * 0.5 * direct * 1.03);
        let capped = cast(5).unwrap();
        assert_eq!(capped.overwhelmed_after, 5);
        close(capped.damage[1], 1494. * 0.5 * direct * 1.05);
        assert_eq!(cast(6), Err(Error::Stats));
    }

    #[test]
    fn requires_bladestorm_and_nonzero_hasted_period() {
        let f = Fury::new(&[]).unwrap();
        let mut stats = inputs(&f);
        let state = BladestormState::default();
        assert_eq!(
            f.bladestorm(&stats, DPS, CriticalDamage::default(), state),
            Err(Error::Entry)
        );
        let f = Fury::new(&[(112284, 1), (117385, 1)]).unwrap();
        assert_eq!(
            f.bladestorm(&stats, DPS, CriticalDamage::default(), state)
                .unwrap()
                .demise_cap,
            0
        );
        stats.attack_haste = 0.;
        assert_eq!(
            f.bladestorm(&stats, DPS, CriticalDamage::default(), state),
            Err(Error::Stats)
        );
    }
}
