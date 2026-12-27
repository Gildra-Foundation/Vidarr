//! Static score for prioritizing level 90 market candidates, not a combat
//! prediction. Resolve effects, set bonuses and rotations in the full model.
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

/// Estimated change when a potion selects a different rating. The snapshot
/// includes non-gear contributions at activation. Unknown transitions have
/// no adjustment and still require combat verification.
#[derive(Clone, Copy, Debug)]
pub struct PotionResponse {
    offset: [i64; 4],
    from: (usize, usize),
    to: (usize, usize),
    factor: f64,
}

fn targets(ratings: [i64; 4]) -> (usize, usize) {
    // 18428cd unique_gear::secondary_ratings prefers versatility on ties.
    let high = (0..4).max_by_key(|&i| ratings[i]).unwrap();
    let low = (0..4).rev().min_by_key(|&i| ratings[i]).unwrap();
    (high, low)
}

impl PotionResponse {
    pub fn new(
        gear: &[i32; 46],
        baseline: [i32; 4],
        before: [i32; 4],
        after: [i32; 4],
        factor: f64,
    ) -> Result<Self, Error> {
        let from = targets(before.map(i64::from));
        let to = targets(after.map(i64::from));
        if from == to
            || targets(baseline.map(i64::from)) != from
            || !factor.is_finite()
            || factor <= 0.
        {
            return Err(Error::Stats);
        }
        let offset = std::array::from_fn(|i| i64::from(baseline[i]) - i64::from(gear[27 + i]));
        Ok(Self {
            offset,
            from,
            to,
            factor,
        })
    }
    pub fn multiplier(&self, gear: &[i32; 46]) -> Option<f64> {
        let pair = targets(std::array::from_fn(|i| {
            self.offset[i] + i64::from(gear[27 + i])
        }));
        if pair == self.from {
            Some(1.)
        } else if pair == self.to {
            Some(self.factor)
        } else {
            None
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn potion_uses_composite_ratings_and_checks_both_targets() {
        assert_eq!(targets([10, 10, 10, 10]), (3, 3));
        let mut gear = [0; 46];
        gear[27..31].copy_from_slice(&[225, 163, 81, 0]);
        let base = [225, 163, 246, 0];
        let before = [246, 163, 246, 0];
        let after = [247, 163, 246, 0];
        assert!(PotionResponse::new(&gear, base, before, before, 1.).is_err());
        assert!(PotionResponse::new(&gear, base, before, after, f64::NAN).is_err());
        let response = PotionResponse::new(&gear, base, before, after, 1.19).unwrap();
        gear[27] = 246;
        assert_eq!(response.multiplier(&gear), Some(1.));
        gear[27] = 247;
        assert_eq!(response.multiplier(&gear), Some(1.19));
        gear[30] = 200;
        assert_eq!(response.multiplier(&gear), None);
    }
}
