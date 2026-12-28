//! Executioner's Wrath (M70 sc_warrior.cpp:1091,4578–4579,8478).
//! Execute's resource grant is already in execute.rs. Its second effect
//! refreshes one aura, even for an Execute enabled by Sudden Death. The
//! four Rampage children check it at impact and never consume it.
use crate::{fury::rampage::HITS, shared_modifier, spell, Error, Lifetime, Ms, Op};

#[derive(Clone, Copy)]
pub(super) struct Wrath {
    pub(super) duration_us: u64,
    pub(super) multiplier: f64,
}

impl Wrath {
    pub(super) fn new() -> Result<Self, Error> {
        let driver = spell(1265570).ok_or(Error::Entry)?;
        let aura = driver
            .effects()
            .find(|e| e.effect.index == 2 && e.effect.op == Op::ProcLink)
            .and_then(|e| spell(e.effect.trigger))
            .ok_or(Error::Entry)?;
        let Some(Lifetime::Finite(ms)) = aura.timing.duration else {
            return Err(Error::Entry);
        };
        if aura.id != 1265575
            || ms == 0
            || driver.proc_percent.unwrap_or(0) < 100
            || driver.timing.internal_ms.unwrap_or(0) != 0
            || aura.max_stacks.unwrap_or(1) != 1
            || aura.timing.internal_ms.unwrap_or(0) != 0
            || aura.proc_percent.unwrap_or(100) < 100
        {
            return Err(Error::Entry);
        }
        let multiplier = shared_modifier(&HITS, |hit| {
            aura.effects().find_map(|e| e.amount_factor(hit, false))
        })?;
        Ok(Self {
            duration_us: ms.checked_mul(1000).ok_or(Error::Overflow)?,
            multiplier,
        })
    }

    /// Age zero denotes no aura at a decision. A fresh grant has already
    /// aged by a full decision interval at the next state. Use cumulative
    /// unhasted work so splitting a wait cannot round the lifetime twice.
    pub(super) fn advance(
        &self,
        age: u16,
        execute: bool,
        delta: Ms,
        elapsed: impl Fn(Ms) -> u64,
    ) -> Result<u16, Error> {
        if delta == 0 {
            return Err(Error::Stats);
        }
        if !execute && age == 0 {
            return Ok(0);
        }
        let previous = if execute { 0 } else { Ms::from(age) };
        let next = previous.checked_add(delta).ok_or(Error::Overflow)?;
        if elapsed(next) >= self.duration_us {
            return Ok(0);
        }
        next.try_into().map_err(|_| Error::Overflow)
    }

    pub(super) fn factor(&self, age_us: u64, delay_us: u64) -> f64 {
        if age_us != 0 && delay_us < self.duration_us.saturating_sub(age_us) {
            self.multiplier
        } else {
            1.
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{
        critical::CriticalDamage,
        fury::{execute::ExecuteState, rampage::RampageState, Fury},
    };

    #[test]
    fn refresh_and_expiry_use_wall_time_including_partial_waits() {
        let w = Wrath::new().unwrap();
        let elapsed = |ms| (ms * 1_333_333 + 750) / 1500;
        assert_eq!(w.advance(0, false, 1500, elapsed), Ok(0));
        assert_eq!(w.advance(0, true, 1500, elapsed), Ok(1500));
        assert_eq!(w.advance(3000, true, 1500, elapsed), Ok(1500));
        // Three GCDs fit by one microsecond, even across a split wait.
        let first = w.advance(3000, false, 500, elapsed).unwrap();
        assert_eq!(w.advance(first, false, 1000, elapsed), Ok(4500));
        assert_eq!(w.advance(3000, false, 1500, elapsed), Ok(4500));
        assert_eq!(w.advance(4500, false, 500, elapsed), Ok(0));
        assert_eq!(w.advance(3000, false, 1000, |ms| ms * 1000), Ok(0));
        assert_eq!(w.advance(0, true, 0, elapsed), Err(Error::Stats));
        assert_eq!(w.advance(u16::MAX, false, 1, |_| 1), Err(Error::Overflow));
    }

    #[test]
    fn split_rampage_applies_the_multiplier_only_before_expiry() {
        let w = Wrath::new().unwrap();
        let hits = |age| [0, 300_000, 900_000, 900_000].map(|d| w.factor(age, d));
        assert_eq!(hits(0), [1.; 4]);
        assert_eq!(hits(3_099_999), [1.1; 4]);
        assert_eq!(hits(3_100_000), [1.1, 1.1, 1., 1.]);
        assert_eq!(hits(3_700_000), [1.1, 1., 1., 1.]);
        assert_eq!(hits(4_000_000), [1.; 4]);
    }

    #[test]
    fn grant_and_direct_bonus_are_separate_from_cost_and_refunds() {
        let w = Wrath::new().unwrap();
        let plain = Fury::new(&[(112277, 1), (112216, 1), (112281, 1)]).unwrap();
        let fury = Fury::new(&[(112277, 1), (112216, 1), (112281, 1), (136453, 1)]).unwrap();
        let stats = fury.precombat("pandaren", &[], false).unwrap();
        let weapons = [100., 90.];
        let critical = CriticalDamage::default();
        for recklessness in [false, true] {
            let execute = |f: &Fury| {
                f.execute(
                    &stats,
                    weapons,
                    critical,
                    ExecuteState {
                        recklessness,
                        ..Default::default()
                    },
                )
                .unwrap()
            };
            let (before, after) = (execute(&plain), execute(&fury));
            assert_eq!(before.damage, after.damage);
            assert_eq!(before.minimum_cost, after.minimum_cost);
            assert_eq!(before.maximum_cost, after.maximum_cost);
            assert_eq!(
                after.rage.points() - before.rage.points(),
                if recklessness { 7.5 } else { 5. }
            );
            assert_eq!(w.duration_us, after.executioners_wrath_ms * 1000);
            let rampage = |executioners_wrath| {
                fury.rampage(
                    &stats,
                    weapons,
                    critical,
                    RampageState {
                        recklessness,
                        executioners_wrath,
                        ..Default::default()
                    },
                )
                .unwrap()
            };
            let (ordinary, buffed) = (rampage(false), rampage(true));
            assert_eq!(ordinary.cost, buffed.cost);
            assert_eq!(ordinary.outcomes(), buffed.outcomes());
            for (hit, enhanced) in ordinary.damage.into_iter().zip(buffed.damage) {
                assert!((enhanced / hit - w.factor(1_500_000, 0)).abs() < 1e-12);
            }
        }
    }
}
