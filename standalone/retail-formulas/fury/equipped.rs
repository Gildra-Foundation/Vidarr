//! Static contributions only. Does not authorize a combat model for the
//! imported items, set bonuses, action list, race or Omnium runes.
use super::{raw, Fury};
use crate::{
    ratings::{Attributes, Ratings},
    Error, Op,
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
        self.precombat_with_berserk(race, items, full_plate, 0)
            .map(|(stats, _)| stats)
    }

    /// Snapshot at a known number of live Berserk stacks. The second value is
    /// *unbuffed* strength after armor and plate specialization, before floor.
    /// Stack gains, expirations and the first hit of Rampage belong to the caller.
    pub fn precombat_with_berserk(
        &self,
        race: &str,
        items: &[ItemStats],
        full_plate: bool,
        stacks: u8,
    ) -> Result<(Precombat, f64), Error> {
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
        let unscaled = f64::from(base.strength) + totals.strength + extra;
        // Live 18428cd: warrior_t::composite_attribute includes armor strength.
        // parse_effects.cpp:845-854 combines the attribute multipliers before
        // player_t::get_attribute applies them and floors once. Reassociating
        // the products can move an integer boundary by one point of strength.
        let strength = (unscaled * (plate * self.berserk_factor(stacks)?)).floor();
        let attack_power = (strength * self.power_factor()).floor();
        if !armor.is_finite() || !attack_power.is_finite() {
            return Err(Error::Overflow);
        }
        let mastery = crate::spell(76856).ok_or(Error::Entry)?.effects[2].sp;
        let stats = Precombat {
            strength,
            armor,
            attack_power,
            crit: 0.05 + bonuses.crit + self.raw(112248, 1) / 100.,
            attack_haste: ((1. + bonuses.haste) * (1. + self.raw(112224, 1) / 100.)).recip(),
            mastery_points: 8. + bonuses.mastery_points,
            mastery: (8. + bonuses.mastery_points) * mastery / 100.,
            damage_versatility: bonuses.damage_versatility,
        };
        Ok((stats, unscaled * plate))
    }

    fn berserk_factor(&self, stacks: u8) -> Result<f64, Error> {
        if stacks == 0 {
            return Ok(1.);
        }
        // sc_warrior.cpp:5793-5796, 7700-7702: only tier I grants the buff.
        let driver = self.entry(137004).ok_or(Error::Entry)?;
        let link = driver
            .effects()
            .find(|b| b.effect.index == 2 && b.effect.op == Op::ProcLink)
            .ok_or(Error::Entry)?;
        if link.effect.trigger != 1269349 {
            return Err(Error::Entry);
        }
        let buff = crate::spell(link.effect.trigger).ok_or(Error::Entry)?;
        if u16::from(stacks) > buff.max_stacks.ok_or(Error::Entry)? {
            return Err(Error::Stats);
        }
        let strength = buff
            .effects()
            .find(|b| b.effect.id == 1281122 && b.effect.op == Op::Multiplier)
            .ok_or(Error::Entry)?;
        let step = strength.raw() * strength.effect.passive_scale / 100.;
        Ok(1. + step * f64::from(stacks))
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

#[cfg(test)]
mod tests {
    use super::*;

    fn item_for_total(strength: f64) -> ItemStats {
        ItemStats {
            strength: strength - f64::from(Attributes::base(72, 24).unwrap().strength),
            ..ItemStats::default()
        }
    }

    #[test]
    fn berserk_requires_the_driver_and_a_valid_stack_count() {
        let plain = Fury::new(&[]).unwrap();
        let (base, raw) = plain.precombat_with_berserk("dwarf", &[], true, 0).unwrap();
        assert_eq!(base.strength, raw.floor());
        assert!(matches!(
            plain.precombat_with_berserk("dwarf", &[], true, 1),
            Err(Error::Entry)
        ));
        let fury = Fury::new(&[(137004, 1)]).unwrap();
        for stacks in [11, u8::MAX] {
            assert!(matches!(
                fury.precombat_with_berserk("dwarf", &[], false, stacks),
                Err(Error::Stats)
            ));
        }
    }

    #[test]
    fn berserk_scales_fractional_armor_strength_before_displayed_attack_power() {
        let fury = Fury::new(&[(137004, 1), (112233, 2), (134033, 1)]).unwrap();
        let item = ItemStats {
            armor: 9.,
            bonus_armor: 0.9,
            ratings: [617., 1041., 1034., 56.],
            ..item_for_total(1000.)
        };
        let base = fury.precombat("pandaren", &[item], false).unwrap();
        for (stacks, strength) in [(0, 1000.), (1, 1031.), (10, 1301.)] {
            let (stats, raw) = fury
                .precombat_with_berserk("pandaren", &[item], false, stacks)
                .unwrap();
            assert_eq!(raw, 1000.99);
            assert_eq!(stats.strength, strength);
            assert_eq!(stats.attack_power, (strength * 1.03).floor());
            assert_eq!(stats.armor, 9.9);
            assert_eq!(stats.crit, base.crit);
            assert_eq!(stats.attack_haste, base.attack_haste);
            assert_eq!(stats.mastery_points, base.mastery_points);
            assert_eq!(stats.mastery, base.mastery);
            assert_eq!(stats.damage_versatility, base.damage_versatility);
        }
    }

    #[test]
    fn plate_and_berserk_are_combined_before_multiplying_strength() {
        let fury = Fury::new(&[(137004, 1)]).unwrap();
        for (total, stacks, expected) in [(1000., 6, 1238.), (800., 5, 966.)] {
            let (stats, raw) = fury
                .precombat_with_berserk("pandaren", &[item_for_total(total)], true, stacks)
                .unwrap();
            assert_eq!(raw, total * 1.05);
            assert_eq!(stats.strength, expected);
            assert_eq!(stats.attack_power, expected);
        }
    }
}
