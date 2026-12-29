//! Rage balance at a decision boundary. Gains are conditional on the
//! corresponding hit or proc. Apply the cap before taking expectations.
use super::{raw, Fury, Strike};
use crate::{spell, Error, Op, Stats, Value};

/// One unit is 0.05 rage (a 0.1 auto-attack grant times 1.5 under Recklessness).
/// Reject unsupported fractions rather than shifting a spend threshold.
#[derive(Hash, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Debug, Default)]
pub struct Rage(u16);

impl Rage {
    pub(super) fn units(self) -> u16 {
        self.0
    }

    pub(super) fn from_units(units: u16) -> Self {
        Self(units)
    }

    pub fn from_points(points: f64) -> Result<Self, Error> {
        let ticks = 20. * points;
        if !(0. ..=u16::MAX as f64).contains(&ticks) || (ticks - ticks.round()).abs() > 1e-8 {
            return Err(Error::Stats);
        }
        Ok(Self(ticks.round() as u16))
    }

    pub fn points(self) -> f64 {
        f64::from(self.0) / 20.
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Balance {
    pub remaining: Rage,
    pub wasted: Rage,
}

#[derive(Clone, Copy)]
pub struct RageRules {
    cap: Rage,
    pub(super) generator_factor: f64,
    improved_whirlwind: bool,
}

impl Fury {
    /// Complete balance rules for an actor on the static-gear path.
    pub fn rage_rules_for(&self, race: &str, recklessness: bool) -> Result<RageRules, Error> {
        self.rage_rules(recklessness)?
            .with_race(self.race_id(race)?)
    }

    /// Base class rules before racial modifiers. For an actor's cap and
    /// balance use rage_rules_for. Generator amounts are independent of race.
    /// Live 18428cd, power_type_data.inc (Rage), Overwhelming Rage 382767
    /// and warrior_t::resource_gain. Refunds do not get the generator factor.
    pub fn rage_rules(&self, recklessness: bool) -> Result<RageRules, Error> {
        if recklessness && self.entry(112281).is_none() {
            return Err(Error::Entry);
        }
        let cap = Rage::from_points((1000. + self.raw(112245, 1)) / 10.)?;
        Ok(RageRules {
            cap,
            generator_factor: if recklessness {
                1. + raw(1719, 1) / 100.
            } else {
                1.
            },
            improved_whirlwind: self.entry(112298).is_some(),
        })
    }
}

impl RageRules {
    fn with_race(mut self, id: u8) -> Result<Self, Error> {
        // M70 race 7, Expansive Mind (154746#1, resource 1, +5%).
        // compute_max_resource floors once AFTER flat Overwhelming Rage
        // and the multiplier. No temporary max-rage effect is admitted.
        if id == 7 {
            self.cap = Rage::from_points((self.cap.points() * 1.05).floor())?;
        }
        Ok(self)
    }

    pub fn cap(&self) -> Rage {
        self.cap
    }

    pub fn strike(&self, strike: Strike) -> Result<Rage, Error> {
        let id = match strike {
            Strike::Bloodthirst => 23881,
            Strike::Bloodbath => 335096,
            Strike::RagingBlow => 85288,
            Strike::CrushingBlow => 335097,
        };
        let term = spell(id)
            .ok_or(Error::Entry)?
            .effects()
            .find(|e| e.effect.op == Op::Resource && e.effect.resource == "rage")
            .ok_or(Error::Entry)?;
        let Value::Number(Op::Resource, points) = term.evaluate(Stats::default())? else {
            return Err(Error::Entry);
        };
        Rage::from_points(points * self.generator_factor)
    }

    /// The 12.1+ rule in whirlwind_fury_t. Only the extra grant is target-capped.
    pub fn whirlwind(&self, targets: u16) -> Result<Rage, Error> {
        if targets == 0 {
            return Err(Error::Stats);
        }
        let extra = if self.improved_whirlwind {
            raw(190411, 2) * f64::from(targets).min(raw(190411, 3))
        } else {
            0.
        };
        Rage::from_points((raw(190411, 1) + extra) * self.generator_factor)
    }

    /// Cost is checked before any conditional refund or other incoming rage.
    /// None means this action is unaffordable in the given state.
    pub fn balance(&self, current: Rage, cost: Rage, gain: Rage) -> Result<Option<Balance>, Error> {
        if current > self.cap {
            return Err(Error::Stats);
        }
        let Some(after_cost) = current.0.checked_sub(cost.0) else {
            return Ok(None);
        };
        let accepted = gain.0.min(self.cap.0 - after_cost);
        Ok(Some(Balance {
            remaining: Rage(after_cost + accepted),
            wasted: Rage(gain.0 - accepted),
        }))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn rage(v: f64) -> Rage {
        Rage::from_points(v).unwrap()
    }

    #[test]
    fn expansive_mind_modifies_only_the_final_resource_cap() {
        for extra in [false, true] {
            let mut talents = vec![(112281, 1)];
            if extra {
                talents.push((112245, 1));
            }
            let build = Fury::new(&talents).unwrap();
            for active in [false, true] {
                let plain = build.rage_rules(active).unwrap();
                let gnome = plain.with_race(7).unwrap();
                let cap = if extra { 136 } else { 105 };
                assert_eq!(gnome.cap(), rage(cap as f64));
                for id in (1..=32).filter(|&id| id != 7) {
                    assert_eq!(plain.with_race(id).unwrap().cap(), plain.cap());
                }
                assert_eq!(
                    gnome.strike(Strike::Bloodthirst),
                    plain.strike(Strike::Bloodthirst)
                );
                assert_eq!(gnome.whirlwind(1), plain.whirlwind(1));
                // Exhaust all admissible starting balances on the exact
                // lattice, including costs, refunds and overflow.
                let limit: u16 = cap * 20;
                for current in 0..=limit {
                    for (cost, gain) in [(0, 0), (0, 189), (1600, 400), (400, 900), (0, 3000)] {
                        let after = gnome
                            .balance(
                                Rage::from_units(current),
                                Rage::from_units(cost),
                                Rage::from_units(gain),
                            )
                            .unwrap();
                        let expected = current.checked_sub(cost).map(|paid| {
                            let total = paid + gain;
                            (total.min(limit), total.saturating_sub(limit))
                        });
                        assert_eq!(
                            after.map(|v| (v.remaining.units(), v.wasted.units())),
                            expected
                        );
                    }
                }
                assert_eq!(
                    gnome.balance(
                        Rage::from_units(limit + 1),
                        Rage::default(),
                        Rage::default()
                    ),
                    Err(Error::Stats)
                );
            }
            assert!(build.rage_rules_for("unknown", false).is_err());
            assert_eq!(
                build.rage_rules_for("goblin", false).unwrap().cap(),
                build.rage_rules(false).unwrap().cap()
            );
        }
    }

    #[test]
    fn charge_the_full_cost_before_refunding() {
        let rules = Fury::new(&[(112281, 1)]).unwrap().rage_rules(true).unwrap();
        assert_eq!(rules.cap(), rage(100.));
        assert_eq!(rules.balance(rage(79.95), rage(80.), rage(8.)), Ok(None));
        let result = rules
            .balance(rage(80.), rage(80.), rage(8.))
            .unwrap()
            .unwrap();
        assert_eq!((result.remaining, result.wasted), (rage(8.), rage(0.)));
        assert_eq!(
            rules.balance(rage(100.05), rage(0.), rage(0.)),
            Err(Error::Stats)
        );
        assert!(Rage::from_points(0.01).is_err());
    }

    #[test]
    fn conditional_overflow_preserves_fractional_rage() {
        let rules = Fury::new(&[(112245, 1)])
            .unwrap()
            .rage_rules(false)
            .unwrap();
        assert_eq!(rules.cap(), rage(130.));
        let b = rules
            .balance(rage(129.9), rage(0.), rage(9.45))
            .unwrap()
            .unwrap();
        assert_eq!((b.remaining, b.wasted), (rage(130.), rage(9.35)));
    }

    #[test]
    fn generators_use_dbc_units_and_correct_target_cap() {
        let f = Fury::new(&[]).unwrap();
        assert!(f.rage_rules(true).is_err());
        let ordinary = f.rage_rules(false).unwrap();
        let empowered = Fury::new(&[(112298, 1), (112281, 1)])
            .unwrap()
            .rage_rules(true)
            .unwrap();
        for (strike, base) in [
            (Strike::Bloodthirst, 8.),
            (Strike::Bloodbath, 8.),
            (Strike::RagingBlow, 12.),
            (Strike::CrushingBlow, 12.),
        ] {
            assert_eq!(ordinary.strike(strike), Ok(rage(base)));
            assert_eq!(empowered.strike(strike), Ok(rage(base * 1.5)));
        }
        assert!(ordinary.whirlwind(0).is_err());
        assert_eq!(ordinary.whirlwind(10), Ok(rage(3.)));
        assert_eq!(empowered.whirlwind(1), Ok(rage(6.)));
        assert_eq!(empowered.whirlwind(10), Ok(rage(12.)));
    }
}
