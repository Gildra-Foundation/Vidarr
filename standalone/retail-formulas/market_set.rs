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
