//! Mag'har Orc, Live 69587, level 90. The Fury APL casts Ancestral Call
//! after Charge and before Recklessness. The scheduler owns the roll and expiry.

use crate::Error;
use retail_combat::Ms;

/// Spell 274738 has no GCD. Buffs 274739..=274742 share one duration.
pub const COOLDOWN_MS: Ms = 120_000;
pub const DURATION_MS: Ms = 15_000;

// Effects 727248..=727251, scaling class -1 (Item), level 90.
// stat_buff_t::update_player_buff_stat truncates after adding stat_fp_epsilon.
pub const RATING: f64 = ((1.716 * 131.0804863 + 0.001) as u32) as f64;

/// Return the two equally likely rating indices at cast time. The input is
/// current raw crit, haste, mastery and versatility including temporary ratings.
/// SimC util::stat_value compares rounded ratings before diminishing returns.
/// Equal values keep the initial spell ID order for the first cast.
pub fn top_two(ratings: [f64; 4]) -> Result<[usize; 2], Error> {
    if ratings.iter().any(|r| !r.is_finite() || *r < 0.) {
        return Err(Error::Stats);
    }
    let raw = ratings.map(f64::round);
    let mut order = [0, 1, 2, 3];
    order.sort_by(|&a, &b| raw[b].partial_cmp(&raw[a]).unwrap());
    Ok([order[0], order[1]])
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::critical::CriticalDamage;
    use crate::fury::controlled::ProbeRace;
    use crate::ratings::{Attributes, MAGHAR_ORC};

    #[test]
    fn maghar_base_attributes_and_neutral_secondary_ratings() {
        let race = ProbeRace::from_profile("race=maghar_orc\nlevel=90\nspec=fury").unwrap();
        assert_eq!(race, ProbeRace::MagharOrc);
        assert_eq!(
            Attributes::base(72, MAGHAR_ORC).unwrap(),
            Attributes {
                strength: 623,
                agility: 425,
                stamina: 4601,
                intellect: 421,
            }
        );
        let (stats, ap) = race.stats(0., [460., 440., 460., 540.], [1., 2.]).unwrap();
        assert_eq!((ap, stats.main_ap, stats.off_ap), (623., 629., 635.));
        assert_eq!(stats.critical, CriticalDamage::default());
        assert_eq!(stats.crit, 0.05 + 0.1);
        assert_eq!(stats.haste, 0.1);
        assert_eq!(stats.mastery_points, 18.);
        assert_eq!(stats.versatility, 0.1);
    }

    #[test]
    fn maghar_ranks_raw_totals_at_dr_cap_and_breaks_ties_in_spell_order() {
        let capped = [11_000., 12_000., 13_000., 14_000.];
        assert_eq!(top_two(capped), Ok([3, 2]));
        let convert = |raw| {
            crate::ratings::Ratings::secondary(raw)
                .convert([1.; 4])
                .unwrap()
        };
        assert_eq!(convert(capped), convert(capped.map(|r| r + RATING)));
        assert_eq!(top_two([1100.; 4]), Ok([0, 1]));
        assert_eq!(top_two([1., 2., 2.4, 3.]), Ok([3, 1]));
    }

    #[test]
    fn maghar_opening_uses_ratings_before_dr() {
        assert_eq!((COOLDOWN_MS, DURATION_MS, RATING), (120_000, 15_000, 224.));
        assert_eq!(top_two([751., 707., 1161., 309.]), Ok([2, 0]));
        assert_eq!(top_two([740., 750., 747., 770.]), Ok([3, 1]));
        assert_eq!(top_two([0.; 4]), Ok([0, 1]));
        for bad in [f64::NAN, f64::INFINITY, -0.5] {
            assert_eq!(top_two([bad, 2., 3., 4.]), Err(Error::Stats));
        }
    }
}
