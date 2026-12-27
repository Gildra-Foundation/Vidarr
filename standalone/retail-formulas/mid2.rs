//! Native MID2 Venomcursed armor and the selected five Omnium runes.
//! The caller decides which hits and auras are eligible in its rotation.
use crate::{Error, Ms, MID2 as M};
/// Level 344 sources of 1307906 on the MID2 Hunter. Jewelry scales
/// separately, but all contributors share a single 1307910 rating change.
#[derive(Clone, Copy)]
pub struct VenomSources {
    pub armor_and_weapon: u8,
    pub necklace: bool,
}
impl VenomSources {
    pub fn ratings(self) -> Result<(i32, i32), Error> {
        if self.armor_and_weapon > 2 || (self.armor_and_weapon == 0 && !self.necklace) {
            return Err(Error::Entry);
        }
        let weight = f64::from(self.armor_and_weapon) + if self.necklace { M.jewelry } else { 0. };
        Ok(((M.crit_value * weight) as i32, (M.penalty * weight) as i32))
    }
}
impl From<u8> for VenomSources {
    fn from(armor_and_weapon: u8) -> Self {
        Self {
            armor_and_weapon,
            necklace: false,
        }
    }
}

#[test]
fn shared_critical_strike_uses_jewelry_scaling_before_truncation() {
    let with_neck = |armor_and_weapon| {
        VenomSources {
            armor_and_weapon,
            necklace: true,
        }
        .ratings()
    };
    assert_eq!(with_neck(0).unwrap(), (550, -91));
    assert_eq!(with_neck(1).unwrap(), (927, -154));
    assert_eq!(with_neck(2).unwrap(), (1305, -217));
    assert!(with_neck(3).is_err());
    assert!(VenomSources::from(0).ratings().is_err());
    assert_eq!(
        VenomSources::from(1).ratings().unwrap(),
        (M.leg_up, M.leg_down)
    );
    assert_eq!(
        VenomSources::from(2).ratings().unwrap(),
        (M.double_up, M.double_down)
    );
}

pub struct Rule {
    pub hunter_mail: f64,
    pub crit_value: f64,
    pub penalty: f64,
    pub jewelry: f64,
    pub leg_up: i32,
    pub leg_down: i32,
    pub double_up: i32,
    pub double_down: i32,
    pub neck_up: i32,
    pub neck_down: i32,
    pub rate: f64,
    pub duration: Ms,
    pub diamond: f64,
    pub lining: u32,
    pub rune_rate: f64,
    pub rune_duration: Ms,
    pub cap: usize,
    pub mastery: f64,
    pub fire: f64,
    pub tick: f64,
    pub dot: Ms,
    pub period: Ms,
}
// Per-stat table coordinates: two leg states and three necklace states.
// Mastery adds one axis for the number of unexpired rune stacks.
pub fn delta(stat: usize, coord: usize) -> f64 {
    let legs = if coord % 2 == 0 {
        0
    } else if stat == 0 {
        M.leg_up
    } else {
        M.leg_down
    };
    let neck = match coord / 2 % 3 {
        0 => 0,
        1 => M.neck_down,
        _ => M.neck_up,
    };
    f64::from(legs + neck) + (M.mastery * (coord / 6) as f64).floor()
}
/// Independent level-344 drivers on the plate and jewelry control.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, Hash)]
pub struct Venomcursed {
    pub legs: bool,
    pub neck: bool,
}
impl Venomcursed {
    pub const BOTH: Self = Self {
        legs: true,
        neck: true,
    };
    pub fn active(self) -> bool {
        self.legs || self.neck
    }
}
