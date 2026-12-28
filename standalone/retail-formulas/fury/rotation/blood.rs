//! Direct strike buffs, Live M70 sc_warrior.cpp:2712-2756,2953-2997,
//! 5775-5778,8471-8473. Each buff is refreshed as a whole. A hit reads
//! the old charges before consumption. The crit flag is shared with Deft
//! Experience, not a second independent Bernoulli trial.
use super::{stacks::Stacks, Action, Fury};
use crate::{shared_modifier, spell, Error, Lifetime, Ms, Op};

#[derive(Clone, Copy, Default, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub(super) struct Auras {
    scent: Stacks,
    drink: Stacks,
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

impl Auras {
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
        Ok(Self {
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
            a.drink.hold(m.duration_us, delta, elapsed)?;
        }
        Ok(a)
    }
}

#[cfg(test)]
mod tests {
    use super::{Action::*, *};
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
