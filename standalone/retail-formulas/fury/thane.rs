//! Inputs for the archived level-81 Blood Elf Mountain Thane.
//! The combat adapter is a single-target experiment. It does not authorize item procs.
use super::{
    controlled::{rage::Weapon, CombatStats},
    equipped::plate_factor,
    Fury,
};
use crate::{
    raid::{Raid, Skyfury},
    ratings::Ratings,
    Error,
};

pub use super::controlled::rage::thane::{Battle, Decision, Player};
mod data;
use data::*;

const ARCHIVE: &str = include_str!("../../fury-poc/hero.simc");

/// SimC reports weapon DPS independently of the rounded damage range.
#[derive(Clone, Copy)]
pub struct Hand {
    pub min: f64,
    pub max: f64,
    pub dps: f64,
    pub speed_ms: u64,
}

/// All 16 slots, including both weapons, before oils or consumables.
/// The caller checks item restrictions, armor types and effect support.
#[derive(Clone, Copy)]
pub struct Equipment {
    pub strength: u32,
    pub armor: u32,
    pub full_plate: bool,
    /// Crit, haste, mastery and versatility.
    pub ratings: [u32; 4],
    pub hands: [Hand; 2],
}

#[derive(Clone, Copy, Default)]
pub struct Buffs {
    pub raid: Raid,
    pub oils: [bool; 2],
    pub food: bool,
    pub flask: bool,
    pub augmentation: bool,
    /// Evaluate the active stat bonus only. Timing belongs to the APL.
    pub potion: bool,
}

impl Buffs {
    /// Passive precombat state. Bloodlust and the potion occur after the snapshot.
    pub const FULL: Self = Self {
        raid: Raid {
            skyfury: Skyfury::Full,
            ..Raid::PASSIVES
        },
        oils: [true; 2],
        food: true,
        flask: true,
        augmentation: true,
        potion: false,
    };
}

pub struct Snapshot {
    /// Preserve this fraction when building temporary strength multipliers.
    pub strength_before_floor: f64,
    pub armor: f64,
    pub displayed_ap: f64,
    pub white_ap: f64,
    pub ratings: [f64; 4],
    /// Fully converted, including Cruel Strikes. Never apply the talent twice.
    pub combat: CombatStats,
    pub weapons: [Weapon; 2],
    pub mastery_bonus: f64,
}

pub struct Thane(Fury);

impl Thane {
    /// Only the checked talent export is supported. Import once per player.
    pub fn from_profile(text: &str) -> Result<Self, Error> {
        for key in ["level=", "race=", "spec=", "talents="] {
            let expected = ARCHIVE.lines().find(|line| line.starts_with(key)).unwrap();
            let mut rows = text
                .lines()
                .map(str::trim)
                .filter(|line| line.starts_with(key));
            if rows.next() != Some(expected) || rows.next().is_some() {
                return Err(Error::Spec);
            }
        }
        let build = Fury(crate::loadout::from_profile(72, text)?.active);
        if build.entry(117400).is_none()
            || text.lines().any(|s| s.trim().starts_with("omnium_talents"))
        {
            return Err(Error::Hero);
        }
        Ok(Self(build))
    }

    /// Archived 120 s control only, with full raid buffs and consumables.
    pub fn battle(&self, gear: Equipment) -> Result<Battle, Error> {
        if !gear.full_plate {
            return Err(Error::Stats);
        }
        Battle::prepare(&self.0, self.prepare(gear, Buffs::FULL)?)
    }

    /// Only for the held 251883 at level 133. M70 grants one rating
    /// in each secondary stat, unlike the tooltip's highest-stat text.
    pub fn battle_with_darkness(&self, gear: Equipment) -> Result<Battle, Error> {
        let mut battle = self.battle(gear)?;
        let mut active = gear;
        for rating in &mut active.ratings {
            *rating = rating.checked_add(1).ok_or(Error::Overflow)?;
        }
        battle.enable_darkness(
            &self.0,
            self.prepare(gear, Buffs::FULL)?,
            self.prepare(active, Buffs::FULL)?,
        )?;
        Ok(battle)
    }

    pub fn prepare(&self, gear: Equipment, buffs: Buffs) -> Result<Snapshot, Error> {
        for hand in gear.hands {
            if !(1_000..=6_000).contains(&hand.speed_ms)
                || !(0. < hand.min && hand.min <= hand.max && hand.max.is_finite())
                || !(0. < hand.dps && hand.dps.is_finite())
            {
                return Err(Error::Stats);
            }
        }
        let build = &self.0;
        let (raid_bonuses, _) = buffs.raid.prepare()?;
        let (armor, extra) = build.armor_terms(f64::from(gear.armor));
        let mut strength = WARRIOR_STRENGTH + BLOOD_ELF_STRENGTH + f64::from(gear.strength);
        let mut ratings = gear.ratings.map(f64::from);
        if buffs.food {
            strength += crate::FURY_FOOD_STRENGTH;
        }
        if buffs.augmentation {
            strength += AUGMENTATION;
        }
        if buffs.potion {
            strength += crate::FURY_POTION_STRENGTH;
        }
        if buffs.flask {
            ratings[2] += crate::FURY_FLASK_MASTERY_RATING;
        }
        for active in buffs.oils {
            if active {
                ratings[0] += OIL;
                ratings[1] += OIL;
            }
        }
        let bonus = Ratings::secondary(ratings).convert_at([1.; 4], &RATING)?;
        let strength_before_floor = (strength + extra) * plate_factor(gear.full_plate);
        let strength = strength_before_floor.floor();
        let multiplier = (1. + raid_bonuses.attack_power) * build.power_factor();
        let power = strength * multiplier;
        // player_t::composite_total_attack_power_by_type truncates only the
        // weapon term, then rounds the sum of the two modified contributions.
        let [main_ap, off_ap] = gear
            .hands
            .map(|w| (power + (w.dps * 6.).floor() * multiplier).round());
        let weapons = gear.hands.map(|w| Weapon {
            speed_ms: w.speed_ms,
            average: (w.min + w.max) / 2.,
        });
        if !main_ap.is_finite()
            || !off_ap.is_finite()
            || weapons.iter().any(|w| !w.average.is_finite())
        {
            return Err(Error::Overflow);
        }
        let mastery_points = 8. + bonus.mastery_points + raid_bonuses.mastery_points;
        let mastery_bonus =
            mastery_points * crate::spell(76856).ok_or(Error::Entry)?.effects[2].sp / 100.;
        let combat = CombatStats {
            main_ap,
            off_ap,
            mastery_points,
            raid_bonuses,
            critical: Default::default(),
            // No level-90 rating source. Rebuild at level 81 after a rating change.
            rating_source: None,
            crit: 0.05 + ARCANE_ACUITY + build.raw(112248, 1) / 100. + bonus.crit,
            haste: (1. + bonus.haste) * (1. + build.raw(112224, 1) / 100.) - 1.,
            versatility: bonus.damage_versatility + raid_bonuses.versatility,
            armor_reduction: BOSS_ARMOR / (ARMOR_COEFFICIENT + BOSS_ARMOR),
        };
        Ok(Snapshot {
            strength_before_floor,
            armor,
            displayed_ap: power.floor(),
            white_ap: power.round(),
            ratings,
            combat,
            weapons,
            mastery_bonus,
        })
    }
}

#[cfg(test)]
pub(super) mod tests;
