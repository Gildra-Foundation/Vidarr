//! Diagnostic PvE set contributions. These are averages before game rounding,
//! not verified native bonuses. Unknown effects must stay visible to callers.
use crate::Error;
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Stat {
    Strength,
    Agility,
    Stamina,
    Intellect,
    Crit,
    Haste,
    Mastery,
    Versatility,
    Dodge,
    Parry,
    Armor,
    FireResistance,
    ShadowResistance,
    ArcaneResistance,
    MeleeCrit,
    MeleeRangedCrit,
    MeleeHaste,
    MeleeRangedHit,
}

impl Stat {
    pub const COUNT: usize = Self::MeleeRangedHit as usize + 1;
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Contribution {
    Average(Stat, f64),
    InactivePvp,
    Unresolved,
}
#[derive(Clone, Copy)]
enum Formula {
    Scaled(Stat, f64, usize, usize),
    PvpOnly,
    Unresolved,
}
include!("market_set_data.rs");

pub(crate) fn item_scale(level: usize) -> Result<f64, Error> {
    if !(1..=SCALE.len()).contains(&level) {
        return Err(Error::Stats);
    }
    Ok(SCALE[level - 1])
}

pub fn pve(spell: u32, level: usize) -> Result<Contribution, Error> {
    if !(1..=SCALE.len()).contains(&level) {
        return Err(Error::Stats);
    }
    let Ok(i) = SPELLS.binary_search_by_key(&spell, |s| s.0) else {
        return Ok(Contribution::Unresolved);
    };
    Ok(match SPELLS[i].1 {
        Formula::Scaled(stat, c, lo, hi) => {
            Contribution::Average(stat, c * SCALE[level.clamp(lo, hi) - 1])
        }
        Formula::PvpOnly => Contribution::InactivePvp,
        Formula::Unresolved => Contribution::Unresolved,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn native_versatility_matches_spell_query() {
        let Contribution::Average(Stat::Versatility, amount) = pve(55564, 90).unwrap() else {
            panic!()
        };
        assert!((amount - 4.708814).abs() < 0.0000005);
        assert_eq!(pve(55564, 30), pve(55564, 90));
        assert_ne!(pve(55564, 29), pve(55564, 30));
    }
    #[test]
    fn unsupported_effects_are_not_zeroes() {
        assert!(matches!(
            pve(41730, 90),
            Ok(Contribution::Average(Stat::MeleeHaste, _))
        ));
        assert!(matches!(
            pve(41731, 90),
            Ok(Contribution::Average(Stat::Armor, _))
        ));
        assert_eq!(SPELLS.len(), 91);
        assert!(SPELLS.windows(2).all(|pair| pair[0].0 < pair[1].0));
        for id in [9233, 131556, 99999999] {
            assert_eq!(pve(id, 90), Ok(Contribution::Unresolved));
        }
        assert_eq!(pve(365043, 90), Ok(Contribution::InactivePvp));
        assert!(pve(55564, 0).is_err());
        assert!(pve(55564, 91).is_err());
    }
}

/// Apply a term only when the corresponding set is active in the encounter.
/// Activation of legacy PvP sets on live servers is still unverified.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum ActionTerm {
    MaxEnergy(f64),
    HastePercent(f64),
    HolyShockPercent(f64),
    DamagePercent(f64),
    GatewaySeconds(f64),
}
include!("market_action_data.rs");

/// Modifiers on final combat events. Callers must deduplicate active spell IDs
/// and keep unsupported effects in their fallback list.
#[derive(Default, Debug)]
pub struct ActionBonuses {
    energy: f64,
    haste: f64,
    shock: f64,
    damage: f64,
    gateway: f64,
}

impl ActionBonuses {
    pub fn add(&mut self, term: ActionTerm) {
        match term {
            ActionTerm::MaxEnergy(x) => self.energy += x,
            ActionTerm::HastePercent(x) => self.haste += x,
            ActionTerm::HolyShockPercent(x) => self.shock += x,
            ActionTerm::DamagePercent(x) => self.damage += x,
            ActionTerm::GatewaySeconds(x) => self.gateway += x,
        }
    }

    pub fn energy_cap(&self, base: f64) -> f64 {
        base + self.energy
    }
    pub fn haste_multiplier(&self) -> f64 {
        1. + self.haste / 100.
    }
    pub fn damage_multiplier(&self, spell: u32, school_mask: u32) -> f64 {
        let generic = if school_mask & 127 != 0 {
            1. + self.damage / 100.
        } else {
            1.
        };
        // The parent cast carries no damage. Apply the bonus once to the payload.
        if spell == 25912 {
            generic * (1. + self.shock / 100.)
        } else {
            generic
        }
    }
    pub fn healing_multiplier(&self, spell: u32) -> f64 {
        if spell == 25914 {
            1. + self.shock / 100.
        } else {
            1.
        }
    }
    pub fn ally_gateway_lockout(&self, seconds: f64) -> f64 {
        (seconds - self.gateway).max(0.)
    }
}

#[cfg(test)]
mod action_tests {
    use super::*;
    #[test]
    fn modifiers_are_scoped_to_payloads() {
        let mut b = ActionBonuses::default();
        for id in [21975, 46832, 58000, 70847, 143395] {
            b.add(action_term(id).unwrap());
        }
        assert_eq!(b.energy_cap(100.), 130.);
        assert_eq!(b.haste_multiplier(), 1.05);
        assert_eq!(b.damage_multiplier(20473, 2), 1.04);
        assert_eq!(b.damage_multiplier(25912, 2), 1.04 * 1.1);
        assert_eq!(b.damage_multiplier(25914, 2), 1.04);
        assert_eq!(b.damage_multiplier(42, 0), 1.);
        assert_eq!(b.healing_multiplier(25914), 1.1);
        assert_eq!(b.healing_multiplier(25912), 1.);
        assert_eq!(b.ally_gateway_lockout(90.), 75.);
        assert_eq!(b.ally_gateway_lockout(10.), 0.);
        assert!(action_term(131633).is_none());
    }
}
