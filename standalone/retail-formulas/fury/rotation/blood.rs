//! Direct strike buffs, Live M70 sc_warrior.cpp:2712-2756,2953-2997,
//! 5775-5778,8471-8473. Each buff is refreshed as a whole. A hit reads
//! the old charges before consumption. The crit flag is shared with Deft
//! Experience, not a second independent Bernoulli trial.
use super::{stacks::Stacks, Action, Branch, Failure, Fury, Model, Reward, State, TERMS};
use crate::markov::{
    rates::Balance,
    renewal::{two_charges, Step},
    rolling,
};
use crate::{shared_modifier, spell, Error, Lifetime, Ms, Op};

#[derive(Clone, Copy, Default, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub(super) struct Auras {
    scent: Stacks,
    drink: Stacks,
    borne: Stacks,
}

#[derive(Clone, Copy)]
struct Modifier {
    duration_us: u64,
    per_stack: f64,
    cap: u8,
}

#[derive(Clone, Copy)]
pub(super) struct Terms {
    scent: Option<Modifier>,
    drink: Option<Modifier>,
    borne: Option<Modifier>,
}

fn modifier(
    fury: &Fury,
    entry: u32,
    id: u32,
    targets: &[u32],
    periodic: bool,
    gcd_us: u64,
) -> Result<Option<Modifier>, Error> {
    let Some(talent) = fury.entry(entry) else {
        return Ok(None);
    };
    let driver = spell(talent.talent().spell).ok_or(Error::Entry)?;
    let link = talent
        .effects()
        .find(|e| e.effect.index == 1 && e.effect.op == Op::ProcLink)
        .ok_or(Error::Entry)?;
    let aura = spell(link.effect.trigger).ok_or(Error::Entry)?;
    let Some(Lifetime::Finite(ms)) = aura.timing.duration else {
        return Err(Error::Entry);
    };
    // These sources are manually triggered at most once per GCD in
    // this list. An extra background strike would invalidate this bound.
    if aura.id != id
        || ms == 0
        || driver.proc_percent.unwrap_or(0) < 100
        || aura.proc_percent.is_some_and(|p| p < 100)
        || [driver, aura]
            .iter()
            .any(|a| a.timing.internal_ms.unwrap_or(0) * 1000 > gcd_us)
    {
        return Err(Error::Entry);
    }
    let per_stack = shared_modifier(targets, |hit| {
        aura.effects().find_map(|e| e.amount_factor(hit, periodic))
    })? - 1.;
    let cap = u8::try_from(aura.max_stacks.unwrap_or(1)).map_err(|_| Error::Overflow)?;
    if cap == 0 || !per_stack.is_finite() || per_stack <= 0. {
        return Err(Error::Entry);
    }
    Ok(Some(Modifier {
        duration_us: ms.checked_mul(1000).ok_or(Error::Overflow)?,
        per_stack,
        cap,
    }))
}

impl Model {
    /// Outside cooldown windows and Imminent Demise, the Slayer law
    /// advances one GCD on every edge. Factor out only Scent. All
    /// crit-correlated effects remain in the physical graph.
    pub(super) fn stationary_with_scent(
        mut self,
        branch: Branch,
    ) -> Result<(Self, Balance<State, TERMS>, rolling::Rates), Failure> {
        let scent = if branch == Branch::Slayer && self.blood.scent.is_some_and(|m| m.cap == 2) {
            self.blood.scent.take()
        } else {
            None
        };
        let (mut base, periodic) = self.stationary()?;
        if let Some(bonus) = scent {
            let rows = base
                .states
                .iter()
                .map(|&s| {
                    let action = self.choose(s)?.ok_or(Error::Entry)?;
                    Ok::<_, Failure>(match action {
                        Action::Rampage => Step::Grant,
                        Action::Bloodthirst => {
                            let amount = self
                                .effects(s, Some(action), None)?
                                .iter()
                                .map(|e| e.probability * e.damage)
                                .sum::<f64>()
                                * self.physical;
                            Step::Spend(amount)
                        }
                        Action::Bloodbath => return Err(Error::Entry.into()),
                        _ => Step::Other,
                    })
                })
                .collect::<Result<Vec<_>, _>>()?;
            let active_steps = (bonus.duration_us - 1) / self.strikes.gcd_us;
            let (reward, residual) = two_charges(&base, &rows, active_steps as usize)?;
            base.rates.per_second[Reward::BloodthirstDps as usize] += reward * bonus.per_stack;
            base.rates.residual = base.rates.residual.max(residual);
        }
        Ok((self, base, periodic))
    }

    pub(super) fn periodic_factor(&self, s: State, action: Option<Action>, offset_us: u64) -> f64 {
        let strike = matches!(action, Some(Action::Bloodthirst | Action::Bloodbath));
        let (end, bonus) = self.blood.periodic(s.blood, strike, |ms| self.elapsed(ms));
        if offset_us < end {
            1. + bonus
        } else {
            1.
        }
    }
}

impl Auras {
    pub(super) fn periodic_age(self) -> u16 {
        self.borne.age
    }
    pub(super) fn damage_stacks(self, action: Action) -> u8 {
        match action {
            Action::Bloodthirst | Action::Bloodbath => self.scent.count,
            Action::RagingBlow | Action::CrushingBlow => self.drink.count,
            _ => 0,
        }
    }
}

impl Terms {
    pub(super) fn new(fury: &Fury, gcd_us: u64) -> Result<Self, Error> {
        // Only retain the timestamp when periodic rewards are possible.
        // Add other periodic sources here as the rotation gains them.
        let borne = if [119139, 136451, 137472, 136735]
            .into_iter()
            .any(|id| fury.entry(id).is_some())
        {
            modifier(
                fury,
                112270,
                1265406,
                &[113344, 262115, 385042, 385060, 388539, 1300690],
                true,
                gcd_us,
            )?
        } else {
            None
        };
        if borne.is_some_and(|m| m.cap != 1) {
            return Err(Error::Entry);
        }
        Ok(Self {
            borne,
            scent: modifier(fury, 136454, 1265399, &[23881, 335096], false, gcd_us)?,
            drink: modifier(
                fury,
                136447,
                1265403,
                &[85384, 96103, 335098, 335100],
                false,
                gcd_us,
            )?,
        })
    }

    pub(super) fn bloodthirst(&self, a: Auras) -> f64 {
        1. + self
            .scent
            .map_or(0., |m| m.per_stack * f64::from(a.scent.count))
    }
    pub(super) fn raging_blow(&self, a: Auras) -> f64 {
        1. + self
            .drink
            .map_or(0., |m| m.per_stack * f64::from(a.drink.count))
    }
    /// Bloodborne refreshes after the hit. Read the updated lifetime
    /// on the ensuing open-left tick interval, including extended bleeds.
    pub(super) fn periodic(
        &self,
        a: Auras,
        refresh: bool,
        elapsed: impl Fn(Ms) -> u64,
    ) -> (u64, f64) {
        let Some(m) = self.borne else { return (0, 0.) };
        let end = if refresh {
            m.duration_us
        } else {
            a.borne.remains(m.duration_us, elapsed)
        };
        (end, m.per_stack)
    }

    /// Keep a fractional wait in thirds until the tick/expiry comparison.
    pub(super) fn periodic_thirds(
        &self,
        a: Auras,
        refresh: bool,
        gcd_us: u64,
        gcd_ms: Ms,
    ) -> (u64, f64) {
        let Some(m) = self.borne else { return (0, 0.) };
        let end = if refresh {
            3 * m.duration_us
        } else {
            a.borne
                .remains(3 * m.duration_us, |age| 3 * age * gcd_us / gcd_ms)
        };
        (end, m.per_stack)
    }

    pub(super) fn advance(
        &self,
        mut a: Auras,
        action: Option<Action>,
        critical: bool,
        delta: Ms,
        elapsed: impl Fn(Ms) -> u64,
    ) -> Result<Auras, Error> {
        let strike = matches!(action, Some(Action::Bloodthirst | Action::Bloodbath));
        if let Some(m) = self.scent {
            if action == Some(Action::Rampage) {
                a.scent.grant(m.cap);
            }
            if strike && a.scent.count > 0 {
                a.scent.spend()?;
            }
            a.scent.hold(m.duration_us, delta, &elapsed)?;
        }
        if let Some(m) = self.drink {
            if strike && critical {
                a.drink.grant(m.cap);
            }
            a.drink.hold(m.duration_us, delta, &elapsed)?;
        }
        if let Some(m) = self.borne {
            if strike {
                a.borne.grant(m.cap);
            }
            a.borne.hold(m.duration_us, delta, elapsed)?;
        }
        Ok(a)
    }
}

#[cfg(test)]
mod tests {
    use super::{Action::*, *};
    #[test]
    fn bloodborne_refreshes_on_either_strike_and_ignores_critical_outcome() {
        let fury = Fury::new(&[(112270, 1), (136451, 1)]).unwrap();
        let t = Terms::new(&fury, 1_000_000).unwrap();
        let us = |ms| ms * 1000;
        let empty = Auras::default();
        assert_eq!(t.periodic(empty, false, us).0, 0);
        let (end, bonus) = t.periodic(empty, true, us);
        assert_eq!(end, 8_000_000);
        assert!((bonus - 0.20).abs() < 1e-14);
        let a = t
            .advance(empty, Some(Bloodthirst), false, 7000, us)
            .unwrap();
        assert_eq!(t.periodic(a, false, us).0, 1_000_000);
        let b = t.advance(a, Some(Bloodbath), true, 1500, us).unwrap();
        assert_eq!(t.periodic(b, false, us).0, 6_500_000);
        let c = t.advance(b, Some(Execute), false, 6500, us).unwrap();
        assert_eq!(t.periodic(c, false, us).0, 0);
    }
    #[test]
    fn bloodborne_preserves_both_fractional_deadlines() {
        let fury = Fury::new(&[(112270, 1), (136451, 1)]).unwrap();
        let t = Terms::new(&fury, 1_000_000).unwrap();
        for gcd in [1_000_000, 1_000_001] {
            let a = t
                .advance(Auras::default(), Some(Bloodthirst), false, 500, |ms| {
                    (ms * gcd + 750) / 1500
                })
                .unwrap();
            assert_eq!(t.periodic_thirds(a, false, gcd, 1500).0, 24_000_000 - gcd);
            assert_eq!(t.periodic_thirds(a, true, gcd, 1500).0, 24_000_000);
            assert_eq!(t.periodic_thirds(Auras::default(), false, gcd, 1500).0, 0);
        }
    }
    fn terms() -> Terms {
        let fury = Fury::new(&[(136447, 1), (136454, 1)]).unwrap();
        Terms::new(&fury, 1_000_000).unwrap()
    }
    fn next(a: Auras, action: Option<Action>, crit: bool, ms: Ms) -> Auras {
        terms().advance(a, action, crit, ms, |t| 1000 * t).unwrap()
    }
    #[test]
    fn scent_refreshes_at_cap_and_spends_one_after_each_replacement() {
        let t = terms();
        let a = next(Auras::default(), Some(Rampage), false, 1000);
        assert_eq!(t.bloodthirst(a), 1.1);
        let b = next(a, Some(Rampage), false, 17000);
        let c = next(b, Some(Rampage), false, 1000);
        assert!((t.bloodthirst(c) - 1.2).abs() < 1e-14);
        let d = next(c, Some(Bloodbath), false, 16000);
        assert_eq!(t.bloodthirst(d), 1.1);
        assert_eq!(t.bloodthirst(next(d, None, false, 1000)), 1.);
        assert_eq!(t.bloodthirst(next(d, Some(Bloodthirst), false, 300)), 1.);
    }

    #[test]
    fn fresh_crit_refreshes_both_strikes_ordinary_hit_does_not_cancel() {
        let t = terms();
        for hit in [Bloodthirst, Bloodbath] {
            let a = next(Auras::default(), Some(hit), true, 1000);
            let b = next(a, Some(hit), false, 1000);
            let c = next(b, Some(CrushingBlow), false, 1000);
            let d = next(c, Some(RagingBlow), false, 1000);
            for s in [a, b, c, next(c, Some(hit), true, 1000)] {
                assert_eq!(t.raging_blow(s), 1.1);
                assert_eq!(t.bloodthirst(s), 1.);
            }
            assert_eq!(t.raging_blow(d), 1.);
        }
    }

    #[test]
    fn duration_uses_wall_time_and_icd_is_checked() {
        let fury = Fury::new(&[(136447, 1), (136454, 1)]).unwrap();
        assert!(Terms::new(&fury, 499_999).is_err());
        let t = terms();
        let a = t
            .advance(Auras::default(), Some(Bloodthirst), true, 6000, |ms| {
                500 * ms
            })
            .unwrap();
        assert_eq!(t.raging_blow(a), 1.1);
        assert_eq!(
            t.raging_blow(t.advance(a, None, false, 2000, |ms| 500 * ms).unwrap()),
            1.
        );
    }
}
