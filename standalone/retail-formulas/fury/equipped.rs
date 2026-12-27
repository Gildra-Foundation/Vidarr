//! Static contributions only. Does not authorize a combat model for the
//! imported items, set bonuses, action list, race or Omnium runes.
use super::{raw, Fury};
use crate::{
    ratings::{Attributes, Ratings},
    Error,
};

#[derive(Default, Clone, Copy)]
pub struct ItemStats {
    pub strength: f64,
    pub ratings: [f64; 4],
    pub armor: f64,
    pub bonus_armor: f64,
}

pub struct Precombat {
    pub strength: f64,
    pub armor: f64,
    pub attack_power: f64,
    pub crit: f64,
    pub attack_haste: f64,
    pub mastery_points: f64,
    pub mastery: f64,
    pub damage_versatility: f64,
}

pub(super) fn plate_factor(full: bool) -> f64 {
    if full {
        1. + raw(86110, 1) / 100.
    } else {
        1.
    }
}

impl Fury {
    /// The two unbuffed level 90 controls have no racial rating multiplier.
    /// Attack power here is the displayed value before adding weapon DPS.
    pub fn precombat(
        &self,
        race: &str,
        items: &[ItemStats],
        full_plate: bool,
    ) -> Result<Precombat, Error> {
        let id = match race {
            "pandaren" => 24,
            "dwarf" => 3,
            _ => return Err(Error::Entry),
        };
        let base = Attributes::base(72, id)?;
        let mut totals = ItemStats::default();
        for item in items {
            if item
                .ratings
                .into_iter()
                .chain([item.strength, item.armor, item.bonus_armor])
                .any(|v| !v.is_finite() || v < 0.)
            {
                return Err(Error::Stats);
            }
            totals.strength += item.strength;
            totals.armor += item.armor;
            totals.bonus_armor += item.bonus_armor;
            for (v, extra) in totals.ratings.iter_mut().zip(item.ratings) {
                *v += extra;
            }
        }
        let bonuses = Ratings::secondary(totals.ratings).convert([1.; 4])?;
        let (armor, extra) = self.armor_terms(totals.armor + totals.bonus_armor);
        let plate = plate_factor(full_plate);
        let strength = ((f64::from(base.strength) + totals.strength + extra) * plate).floor();
        let attack_power = (strength * self.power_factor()).floor();
        if !armor.is_finite() || !attack_power.is_finite() {
            return Err(Error::Overflow);
        }
        let mastery = crate::spell(76856).ok_or(Error::Entry)?.effects[2].sp;
        Ok(Precombat {
            strength,
            armor,
            attack_power,
            crit: 0.05 + bonuses.crit + self.raw(112248, 1) / 100.,
            attack_haste: ((1. + bonuses.haste) * (1. + self.raw(112224, 1) / 100.)).recip(),
            mastery_points: 8. + bonuses.mastery_points,
            mastery: (8. + bonuses.mastery_points) * mastery / 100.,
            damage_versatility: bonuses.damage_versatility,
        })
    }

    pub(super) fn power_factor(&self) -> f64 {
        1. + self.raw(134033, 6) / 100.
    }

    pub(super) fn armor_terms(&self, armor: f64) -> (f64, f64) {
        // Reinforced Plates enters through the generic parser and
        // warrior_t::composite_armor_multiplier in Live 18428cd.
        let plates = 1. + self.raw(112235, 2) / 100.;
        let armor = armor * plates * plates;
        (armor, armor * self.raw(112233, 2) / 100.)
    }
}
