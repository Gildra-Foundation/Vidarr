//! Physical mitigation in Live 18428cd. Creature armor comes from the
//! target level, the denominator constant from the attacker's level.
use crate::Error;

#[derive(Clone, Copy, Debug)]
pub struct Armor {
    pub effective_armor: f64,
    pub attacker_constant: f64,
}

impl Armor {
    // expected_stat.inc rows 84 (creature_armor) and 81 (armor_constant).
    pub const RAID_81: Self = Self {
        effective_armor: 525.,
        attacker_constant: 971.,
    };

    // expected_stat.inc rows 93 (creature_armor) and 90 (armor_constant).
    pub const RAID_90: Self = Self {
        effective_armor: 1470.,
        attacker_constant: 3430.,
    };

    /// util.cpp:3582 and sc_enums.hpp. Do not apply to bleeds or magic.
    pub fn physical_factor(self) -> Result<f64, Error> {
        let a = self.effective_armor;
        let k = self.attacker_constant;
        if !a.is_finite() || a < 0. || !k.is_finite() || k <= 0. {
            return Err(Error::Stats);
        }
        if !(a + k).is_finite() {
            return Err(Error::Overflow);
        }
        Ok(1. - (a / (a + k)).min(0.85))
    }
}

#[test]
fn physical_armor_uses_the_attacker_level_and_caps_reduction() {
    assert!((Armor::RAID_81.physical_factor().unwrap() - 971. / 1496.).abs() < 1e-12);
    assert_eq!(Armor::RAID_90.physical_factor(), Ok(0.7));
    let factor = |a| {
        Armor {
            effective_armor: a,
            ..Armor::RAID_90
        }
        .physical_factor()
    };
    assert_eq!(factor(0.), Ok(1.));
    assert!((factor(999999.).unwrap() - 0.15).abs() < 1e-12);
    assert!(factor(f64::NAN).is_err());
    assert!(factor(-1.).is_err());
}
