//! Timed M70 racials. Activation belongs to the foreground list. No
//! additional random coordinate or independent uptime roll is required.
use super::{
    equipped::{ItemStats, Precombat},
    Fury,
};
use crate::Error;

pub(super) const TROLL_HASTE: f64 = 1.10;

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub(super) enum RacialAction {
    None,
    BloodFury,
    Berserking,
    Fireblood,
    AncestralCall,
}

impl RacialAction {
    // All profile entry points check the M70 identity separately.
    pub(super) fn for_race(race: &str) -> Self {
        match race {
            "orc" => Self::BloodFury,
            "troll" => Self::Berserking,
            "dark_iron_dwarf" => Self::Fireblood,
            "maghar_orc" => Self::AncestralCall,
            _ => Self::None,
        }
    }

    pub(super) fn outcomes(self) -> usize {
        match self {
            Self::None => 0,
            Self::AncestralCall => 2,
            _ => 1,
        }
    }

    // Berserking changes only the speed law, no damage operands.
    pub(super) fn damage_tables(self) -> usize {
        if self == Self::Berserking {
            0
        } else {
            self.outcomes()
        }
    }

    pub(super) fn duration_ms(self) -> u64 {
        match self {
            Self::None => 0,
            Self::BloodFury | Self::AncestralCall => 15_000,
            Self::Fireblood => 8_000,
            Self::Berserking => 12_000,
        }
    }

    pub(super) fn cooldown_ms(self) -> u64 {
        match self {
            Self::None => 0,
            Self::BloodFury | Self::AncestralCall | Self::Fireblood => 120_000,
            Self::Berserking => 180_000,
        }
    }
}

fn fireblood(scale: f64) -> f64 {
    (3. * 0.643087 * scale + 0.001).trunc()
}

impl Fury {
    /// 265221 grants three stacks of 265226#1. Only the aggregate is
    /// truncated. 274738 grants one rounded-down rating bonus before DR.
    pub(super) fn add_racial_stats(
        &self,
        race: &str,
        slot: usize,
        totals: &mut ItemStats,
    ) -> Result<(), Error> {
        let action = RacialAction::for_race(race);
        if !(1..=action.outcomes()).contains(&slot) {
            return Err(Error::Entry);
        }
        let scale = crate::market_set::item_scale(usize::from(self.level()))?;
        match action {
            RacialAction::Fireblood => {
                totals.strength += fireblood(scale);
            }
            RacialAction::AncestralCall => {
                // In the stat-only domain there are no other temporary
                // ratings or multipliers for Mag'har. Percentage buffs
                // do not reorder the ratings. Exclude ambiguous cutoffs.
                let rating = totals.ratings.map(f64::round);
                let mut rank = [0, 1, 2, 3];
                rank.sort_by(|&a, &b| rating[b].total_cmp(&rating[a]));
                if rating[rank[1]] == rating[rank[2]] {
                    return Err(Error::Stats);
                }
                totals.ratings[rank[slot - 1]] += (1.716 * scale + 0.001).trunc();
            }
            _ => {}
        }
        Ok(())
    }

    #[cfg(test)]
    /// Internal projection for attack formulas only. At one AP per strength
    /// the pre-multiplier operand also carries flat AP. Never expose it as a
    /// character sheet or feed it back into a strength multiplier. The second
    /// value includes strength grants and excludes flat AP.
    pub(super) fn precombat_window(
        &self,
        race: &str,
        items: &[ItemStats],
        full_plate: bool,
        stacks: u8,
        active: bool,
    ) -> Result<(Precombat, f64), Error> {
        self.precombat_effect(race, items, full_plate, stacks, usize::from(active))
    }

    pub(super) fn precombat_effect(
        &self,
        race: &str,
        items: &[ItemStats],
        full_plate: bool,
        stacks: u8,
        slot: usize,
    ) -> Result<(Precombat, f64), Error> {
        let (mut stats, raw) = self.project_stats(race, items, full_plate, stacks, slot)?;
        if slot != 0 {
            match RacialAction::for_race(race) {
                RacialAction::None => return Err(Error::Entry),
                RacialAction::BloodFury => {
                    // 20572#1 supplies melee AP. Effect #2 is ranged AP.
                    // Truncate the level-scaled grant before the AP multiplier.
                    let scale = crate::market_set::item_scale(usize::from(self.level()))?;
                    stats.strength += (1.286279 * scale + 0.001).trunc();
                    stats.attack_power = (stats.strength * self.power_factor()).floor();
                }
                RacialAction::Berserking => stats.attack_haste /= TROLL_HASTE,
                RacialAction::Fireblood | RacialAction::AncestralCall => {}
            }
        }
        Ok((stats, raw))
    }
}

#[cfg(test)]
mod grants;

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn only_supported_list_actions_have_windows() {
        for (race, duration, cooldown) in [
            ("orc", 15_000, 120_000),
            ("troll", 12_000, 180_000),
            ("dark_iron_dwarf", 8_000, 120_000),
            ("maghar_orc", 15_000, 120_000),
            ("zandalari_troll", 0, 0),
            ("human", 0, 0),
        ] {
            let action = RacialAction::for_race(race);
            assert_eq!(
                (action.duration_ms(), action.cooldown_ms()),
                (duration, cooldown)
            );
            assert_eq!(action == RacialAction::None, duration == 0);
        }
        let f = Fury::new(&[]).unwrap();
        for r in ["human", "troll ", "Gnome", "unknown"] {
            assert!(matches!(
                f.precombat_window(r, &[], false, 0, true),
                Err(Error::Entry)
            ));
        }
    }

    #[test]
    fn flat_ap_and_haste_commute_with_neither_rounding_nor_rating_conversion() {
        let mut state = 0x681123u32;
        for (level, bonus) in [(81, 52.), (90, 168.)] {
            for multiplier in [false, true] {
                let mut entries = vec![(137004, 1)];
                if multiplier {
                    entries.push((134033, 1));
                }
                let f = Fury::at_level(&entries, level).unwrap();
                for i in 0..1024 {
                    state = state.wrapping_mul(1664525).wrapping_add(1013904223);
                    let gear = [ItemStats {
                        strength: f64::from(state % 20000) / 4.,
                        ratings: [0., f64::from(state % 6000), 0., 0.],
                        ..Default::default()
                    }];
                    let stacks = (i % 11) as u8;
                    for race in ["orc", "troll"] {
                        let (base, raw) = f
                            .precombat_with_berserk(race, &gear, i % 2 == 0, stacks)
                            .unwrap();
                        let (plain, r0) = f
                            .precombat_window(race, &gear, i % 2 == 0, stacks, false)
                            .unwrap();
                        let (live, r1) = f
                            .precombat_window(race, &gear, i % 2 == 0, stacks, true)
                            .unwrap();
                        assert_eq!((raw, raw), (r0, r1));
                        assert_eq!(base.strength, plain.strength);
                        assert_eq!(base.attack_power, plain.attack_power);
                        assert_eq!(base.attack_haste, plain.attack_haste);
                        assert_eq!(base.crit, live.crit);
                        let flat = if race == "orc" { bonus } else { 0. };
                        assert_eq!(live.strength, base.strength + flat);
                        let ratio = if multiplier { 1.03 } else { 1. };
                        assert_eq!(live.attack_power, ((base.strength + flat) * ratio).floor());
                        let rate = if race == "troll" { 1.10 } else { 1. };
                        assert!((live.attack_haste * rate - base.attack_haste).abs() < 2e-15);
                    }
                }
            }
        }
    }
}
