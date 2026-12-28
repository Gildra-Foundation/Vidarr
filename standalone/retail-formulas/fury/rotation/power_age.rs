//! Certificate for discarding only the age of Burst of Power. Its stack
//! count still controls damage, rage, cooldown resets and wasted grants.
use super::{Model, Ms};

const SLOTS: u64 = 10;

// Consider the latest grant or refresh. Its parent is never Bloodthirst
// (BT). Any earlier BT was at least one GCD ago, leaving at most two GCDs
// on its three-GCD cooldown. Idle rows stop at or before BT readiness.
// On the Thane lattice an action straddling readiness adds at most two
// thirds of a GCD. Thus the first ready decision is within eight steps.
//
// Until the second spend, BT stays ready: a spend resets its cooldown.
// The caller checks that the only alternatives are Thunder Blast and
// Rampage (apl.tsv 87–98, both health phases), with no adjacent Rampages.
// In ten such slots at most five are Rampages. Blasts are four GCDs
// apart, except for at most one manual Avatar reset before expiry. Four
// Blasts require a span of at least 4+4+1 = 9 and occupy both ends, so
// then only four Rampages fit in the eight interior slots. In either
// case at least two slots are BT. A background Avatar never resets Blast.
//
// The tenth decision starts nine GCDs after the first. Compare cumulative
// elapsed microseconds with the same rounding as Model::elapsed. Equality
// expires the stacks before the spending decision, so it is excluded.
fn covered(gcd_us: u64, duration_ms: Ms, manual_ms: Option<Ms>) -> bool {
    let steps = 8 + 3 * (SLOTS - 1);
    manual_ms.is_none_or(|cooldown| cooldown >= duration_ms)
        && (u128::from(steps) * u128::from(gcd_us) + 1) / 3 < 1000 * u128::from(duration_ms)
}

/// All modes must use the same representation. The caller excludes Storm
/// Surge across the build, including modes where Avatar is currently down.
pub(super) fn can_fold(model: &Model, manual_ms: Option<Ms>) -> bool {
    let (Some(power), Some(clap), Some(blast)) = (model.power, &model.clap, &model.blast) else {
        return false;
    };
    // The Blast certificate also checks the lattice, strike timers, lack
    // of replacements and Hack and Slash, and the post-Rampage rage bound.
    let recharge = 4 * model.strikes.gcd_ms;
    model.fold_blast_age
        && power.max_stacks == 2
        && clap.iter().all(|c| c.base_cooldown_ms == recharge)
        && blast.iter().all(|b| b.base_cooldown_ms == recharge)
        && covered(model.strikes.gcd_us, power.duration_ms, manual_ms)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn both_profiles_fit_but_ties_and_a_second_reset_are_not_certified() {
        for gcd in [1_222_222, 1_184_919] {
            assert!(covered(gcd, 15_000, Some(90_000)));
            assert!(covered(gcd, 15_000, None));
            assert!(!covered(gcd, 15_000, Some(14_999)));
        }
        assert!(covered(1_199_999, 14_000, Some(14_000)));
        assert!(!covered(1_200_000, 14_000, None));
        assert!(!covered(1_500_000, 15_000, None));
    }

    #[test]
    fn two_slots_remain_even_with_one_short_gap() {
        // Independent packing check. Each run of n free positions can
        // contain ceil(n/2) members of a non-adjacent subset.
        let mut maximum = 0;
        for mask in 0..1_u64 << SLOTS {
            let fixed: Vec<_> = (0..SLOTS).filter(|i| mask & (1 << i) != 0).collect();
            if fixed.windows(2).filter(|w| w[1] - w[0] < 4).count() > 1 {
                continue;
            }
            let mut occupied = mask.count_ones() as u64;
            let mut start = 0;
            for end in fixed.into_iter().chain([SLOTS]) {
                occupied += (end - start).div_ceil(2);
                start = end + 1;
            }
            maximum = maximum.max(occupied);
        }
        assert_eq!(SLOTS - maximum, 2);
    }
}
