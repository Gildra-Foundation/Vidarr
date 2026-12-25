//! Static score for prioritizing level 90 market candidates, not a combat
//! prediction. Effects, tier bonuses and rotation changes need simulation.
use crate::{
    loadout::Loadout,
    ratings::{Attributes, Ratings},
    roster::{self, Primary},
    Error,
};

#[derive(Debug, Clone, Copy)]
pub struct Profile {
    primary: usize,
    base: i32,
    human: bool,
    oil: [bool; 2],
}

impl Profile {
    pub fn new(spec: u16, race: u8, talents: &Loadout) -> Result<Self, Error> {
        let id = match race {
            37 => 15,
            70 => 16,
            1..=11 | 22 | 24..=30 => race,
            _ => return Err(Error::Entry),
        };
        let stats = Attributes::base(spec, id)?;
        let (primary, base) = match roster::get(spec)?.primary {
            Primary::Strength => (0, stats.strength),
            Primary::Agility => (1, stats.agility),
            Primary::Intellect => (3, stats.intellect),
        };
        let active = |id| talents.active.iter().any(|t| t.talent().spell == id);
        // Default APL for 18428cd. Shadowcore Oil has no static ratings.
        let main = match spec {
            65 | 270 => return Err(Error::Entry),
            263 | 264 => false,
            262 => !active(318038),
            66 => !(active(433568) || active(433583)),
            _ => true,
        };
        let off = matches!(
            spec,
            72 | 251 | 255 | 259 | 260 | 261 | 268 | 269 | 577 | 581 | 1480
        );
        Ok(Self {
            primary,
            base,
            human: race == 1,
            oil: [main, off],
        })
    }
    pub fn apply_oil(&self, offhand: bool, stats: &mut [i32; 46]) {
        if self.oil[usize::from(offhand)] {
            // 8052, scale -7 maps to column 14, capped at level 80.
            let amount = (33.63146077 * f64::from(0.4757_f32)).round() as i32;
            stats[27] += amount;
            stats[28] += amount;
        }
    }

    /// Unit elasticity proxy. Mastery uses one percent per point until
    /// class-specific damage responses replace this approximation.
    pub fn priority(&self, totals: &[i32; 46]) -> Result<f64, Error> {
        let ratings = Ratings::secondary(std::array::from_fn(|i| f64::from(totals[27 + i])));
        let b = if self.human {
            ratings.human()?
        } else {
            ratings.convert([1.; 4])?
        };
        let primary = f64::from(self.base) + f64::from(totals[self.primary]);
        if primary <= 0. {
            return Err(Error::Stats);
        }
        Ok(primary
            * (1. + b.crit)
            * (1. + b.haste)
            * (1. + b.damage_versatility)
            * (1. + b.mastery_points / 100.))
    }
}
