//! Static contributions only. Does not authorize a combat model for the
//! imported items, set bonuses, action list, race or Omnium runes.
use super::{
    profile::{ELUNE_DAY, ELUNE_NIGHT},
    raw, Fury,
};
use crate::{
    critical::CriticalDamage,
    ratings::{Attributes, Ratings, Scale},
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
    /// M70 255665. Applies once to hits with a magical school.
    pub magical_affinity: bool,
}

pub(super) fn plate_factor(full: bool) -> f64 {
    if full {
        1. + raw(86110, 1) / 100.
    } else {
        1.
    }
}

// IDs index the same M70 race masks and base attributes used by the
// rotation cache. These passives are valid for the fixed Fury list with
// food off. A new profile or gear source still requires its own validation.
#[derive(Clone, Copy, PartialEq, Eq)]
#[repr(u8)]
enum Racial {
    Human = 1,
    Orc = 2,
    Dwarf = 3,
    NightElf = 4,
    Tauren = 6,
    Gnome = 7,
    Troll = 8,
    Goblin = 9,
    BloodElf = 10,
    Draenei = 11,
    DarkIronDwarf = 12,
    MagharOrc = 14,
    DracthyrHorde = 16,
    DracthyrAlliance = 17,
    HaranirHorde = 20,
    HaranirAlliance = 21,
    Worgen = 22,
    Pandaren = 24,
    PandarenAlliance = 25,
    PandarenHorde = 26,
    Nightborne = 27,
    Highmountain = 28,
    KulTiran = 32,
}

impl Fury {
    fn racial(&self, race: &str) -> Result<Racial, Error> {
        if !matches!(self.level(), 81 | 90) {
            return Err(Error::Entry);
        }
        Ok(match race {
            "human" => Racial::Human,
            "orc" => Racial::Orc,
            "troll" => Racial::Troll,
            "dwarf" => Racial::Dwarf,
            ELUNE_DAY | ELUNE_NIGHT => Racial::NightElf,
            "tauren" => Racial::Tauren,
            "gnome" => Racial::Gnome,
            "goblin" => Racial::Goblin,
            "blood_elf" => Racial::BloodElf,
            "draenei" => Racial::Draenei,
            "dark_iron_dwarf" => Racial::DarkIronDwarf,
            "maghar_orc" => Racial::MagharOrc,
            "dracthyr_horde" => Racial::DracthyrHorde,
            "dracthyr_alliance" => Racial::DracthyrAlliance,
            "haranir_horde" => Racial::HaranirHorde,
            "haranir_alliance" => Racial::HaranirAlliance,
            "worgen" => Racial::Worgen,
            "pandaren" => Racial::Pandaren,
            "pandaren_alliance" => Racial::PandarenAlliance,
            "pandaren_horde" => Racial::PandarenHorde,
            "nightborne" => Racial::Nightborne,
            "highmountain_tauren" => Racial::Highmountain,
            "kul_tiran" => Racial::KulTiran,
            _ => return Err(Error::Entry),
        })
    }

    pub(super) fn race_id(&self, race: &str) -> Result<u8, Error> {
        Ok(self.racial(race)? as u8)
    }

    /// M70 Might of the Mountain 59224#2 and Brawn 154743#2 are
    /// identical all-school +2% multipliers (aura 163, school mask 127).
    pub(super) fn racial_critical(&self, race: &str) -> Result<CriticalDamage, Error> {
        Ok(match self.racial(race)? {
            Racial::Dwarf | Racial::Tauren => CriticalDamage::mountain(),
            // The one-target profile uses the default Humanoid target.
            // Subterranean Predator 1238677#2 (mask 16393) excludes it.
            Racial::HaranirHorde | Racial::HaranirAlliance => CriticalDamage::lash_out(),
            Racial::Human
            | Racial::Orc
            | Racial::Troll
            | Racial::Pandaren
            | Racial::NightElf
            | Racial::Gnome
            | Racial::Goblin
            | Racial::BloodElf
            | Racial::Worgen
            | Racial::Highmountain
            | Racial::PandarenAlliance
            | Racial::PandarenHorde
            | Racial::Nightborne
            | Racial::DarkIronDwarf
            | Racial::MagharOrc
            | Racial::Draenei
            | Racial::DracthyrAlliance
            | Racial::DracthyrHorde
            | Racial::KulTiran => CriticalDamage::default(),
        })
    }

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
        self.precombat_effect(race, items, full_plate, stacks, 0)
    }

    pub(super) fn project_stats(
        &self,
        race: &str,
        items: &[ItemStats],
        full_plate: bool,
        stacks: u8,
        slot: usize,
    ) -> Result<(Precombat, f64), Error> {
        let racial = self.racial(race)?;
        let base = Attributes::base_at(72, racial as u8, self.level())?;
        // Arcane Acuity 154742 and Viciousness 68975 add one percentage
        // point after conversion. Mountaineer 255658 does so for versatility.
        // Time is Money 69042 and Nimble Fingers 92680 multiply haste after conversion.
        // Touch of Elune grants exactly one passive for the whole request:
        // 154796#1 by day or 154797#1 by night. Do not read the wall clock.
        let racial_crit =
            if matches!(racial, Racial::BloodElf | Racial::Worgen) || race == ELUNE_DAY {
                0.01
            } else {
                0.
            };
        let haste = if matches!(racial, Racial::Gnome | Racial::Goblin) || race == ELUNE_NIGHT {
            1.01
        } else {
            1.
        };
        // Brush It Off 291628#1 has the same aura 471 as Mountaineer.
        let vers = if matches!(racial, Racial::Highmountain | Racial::KulTiran) {
            0.01
        } else {
            0.
        };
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
        if slot != 0 {
            self.add_racial_stats(race, slot, &mut totals)?;
        }
        // M70 20598#1 (11597), player.cpp:5822–5887. The Human Spirit
        // multiplies each summed rating before rounding and diminishing returns.
        let ratings = Ratings::secondary(totals.ratings);
        let scale = Scale::for_level(self.level())?;
        let bonuses = if racial == Racial::Human {
            ratings.human_at(scale)?
        } else {
            ratings.convert_at([1.; 4], scale)?
        };
        let (armor, extra) = self.armor_terms(totals.armor + totals.bonus_armor);
        let plate = plate_factor(full_plate);
        // Heroic Presence 6562#1 is a flat, level-scaled strength bonus.
        // Keep its fractional part through plate, armor strength and Berserk.
        let presence = if racial == Racial::Draenei {
            0.25 * crate::market_set::item_scale(usize::from(self.level()))?
        } else {
            0.
        };
        let unscaled = f64::from(base.strength) + presence + totals.strength + extra;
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
        // Awakened 365575#1 adds one point to base mastery. Only the
        // rating contribution passes through diminishing returns.
        let base_mastery = if matches!(racial, Racial::DracthyrAlliance | Racial::DracthyrHorde) {
            9.
        } else {
            8.
        };
        let mastery_points = base_mastery + bonuses.mastery_points;
        let stats = Precombat {
            strength,
            armor,
            attack_power,
            crit: 0.05 + bonuses.crit + self.raw(112248, 1) / 100. + racial_crit,
            attack_haste: ((1. + bonuses.haste) * (1. + self.raw(112224, 1) / 100.) * haste)
                .recip(),
            mastery_points,
            mastery: mastery_points * mastery / 100.,
            damage_versatility: bonuses.damage_versatility + vers,
            magical_affinity: racial == Racial::Nightborne,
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

    #[test]
    fn elkardia_unbuffed_plate_matches_level_81_stat_control() {
        let profile = include_str!("../../fury-poc/hero.simc");
        let build = crate::loadout::from_profile(72, profile).unwrap();
        let entries: Vec<_> = build
            .active
            .iter()
            .filter(|s| matches!(s.talent().tree, 1..=3))
            .map(|s| (s.talent().entry, s.rank()))
            .collect();
        let fury = Fury::at_level(&entries, 81).unwrap();
        assert_eq!(fury.level(), 81);
        // Raw totals for the 16 equipped slots, before armor conversion,
        // plate, oils, raid buffs, consumables, or item effects.
        let items = [ItemStats {
            strength: 277.,
            armor: 404.,
            bonus_armor: 0.,
            ratings: [327., 208., 236., 31.],
        }];
        let (stats, unrounded) = fury
            .precombat_with_berserk("blood_elf", &items, true, 0)
            .unwrap();
        // Independent expected values only in tests. See owned,bare in
        // docs/gildra-engine/fury81-stats-m87.csv (12 decimal places).
        let close = |x: f64, y: f64| assert!((x - y).abs() < 1e-12, "{x} vs {y}");
        close(unrounded, 540.6282);
        assert_eq!((stats.strength, stats.attack_power), (540., 540.));
        close(stats.armor, 488.84);
        close(stats.crit, 0.320723823233);
        close(stats.attack_haste.recip() - 1., 0.160081007886);
        close(stats.mastery_points, 8. + 236. / 13.58403151);
        close(stats.mastery, 0.355226762067);
        close(stats.damage_versatility, 0.019440036923);
        close(
            1. - crate::armor::Armor::RAID_81.physical_factor().unwrap(),
            0.350935828877,
        );
    }

    #[test]
    fn player_level_is_explicit_and_never_inferred_from_race() {
        for level in [0, 80, 82, 89, 91, u8::MAX] {
            assert!(matches!(Fury::at_level(&[], level), Err(Error::Entry)));
        }
        let elf = Fury::at_level(&[], 81).unwrap();
        let bare = elf.precombat("blood_elf", &[], false).unwrap();
        assert_eq!(bare.strength, 189.);
        assert!((bare.crit - 0.06).abs() < 1e-12);
        for (race, strength) in [("dwarf", 194.), ("pandaren", 192.), ("human", 192.)] {
            assert_eq!(elf.precombat(race, &[], false).unwrap().strength, strength);
        }
        for fury in [Fury::new(&[]).unwrap(), Fury::at_level(&[], 90).unwrap()] {
            assert_eq!(fury.level(), 90);
            let b = fury.precombat("blood_elf", &[], false).unwrap();
            assert_eq!(b.strength, 617.);
            assert!((b.crit - 0.06).abs() < 1e-12);
            for (race, strength) in [("dwarf", 622.), ("pandaren", 620.), ("human", 620.)] {
                let stats = fury.precombat(race, &[], false).unwrap();
                assert_eq!((stats.strength, stats.crit), (strength, 0.05));
            }
        }
    }

    #[test]
    fn human_spirit_rounds_summed_ratings_before_diminishing_returns() {
        let fury = Fury::new(&[]).unwrap();
        let gear = [
            ItemStats {
                strength: 124.,
                armor: 1001.,
                ratings: [12., 16., 690., 275.],
                ..ItemStats::default()
            },
            ItemStats {
                strength: 124.,
                ratings: [13., 16., 690., 275.],
                ..ItemStats::default()
            },
        ];
        let stats = fury.precombat("human", &gear, false).unwrap();
        // 25 * 1.02 = 25.5 rounds up. Per-item rounding would leave 25.
        // Mastery alone crosses the first DR threshold of 30 points.
        assert_eq!(
            (stats.strength, stats.attack_power, stats.armor),
            (868., 868., 1001.)
        );
        assert_eq!(stats.crit, 0.05 + 26. / 4600.);
        assert_eq!(stats.attack_haste, 1. / (1. + 33. / 4400.));
        assert!((stats.mastery_points - (8. + 30. + 0.9 * 28. / 46.)).abs() < 1e-12);
        assert_eq!(stats.damage_versatility, 561. / 5400.);
    }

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

#[cfg(test)]
mod racial;
