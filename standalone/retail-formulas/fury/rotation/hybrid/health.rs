//! Linear target health over a fixed horizon. The only health-dependent
//! terms in model_factory are Execute readiness at the decision and the
//! direct Bloodthirst/Bloodbath hit then. Ticks and delayed hand strikes
//! retain their own aura clocks across these boundaries.
use super::{Failure, Fury};
use crate::Error;

// >35, exactly 35, between 35 and 20, <=20. Massacre uses <=35,
// Vicious Contempt uses <35, so the exact boundary can be distinct.
pub(super) const HEALTH: [f64; 4] = [100., 35., 30., 15.];
const MASSACRE: u32 = 112279;
const VICIOUS_CONTEMPT: u32 = 136448;

/// First equivalent index in HEALTH. Prepare a table only for each fixed
/// point of this mapping. Sudden Death can enable Execute in any table.
pub(super) fn representatives(build: &Fury) -> [usize; 4] {
    let massacre = build.entry(MASSACRE).is_some();
    let at = usize::from(massacre);
    let below = if build.entry(VICIOUS_CONTEMPT).is_some() {
        2
    } else {
        at
    };
    [0, at, below, if massacre { below } else { 3 }]
}

#[derive(Clone, Copy, Debug)]
pub(super) struct Health {
    length: u64,
    at_35: u64,
    below_35: u64,
    at_20: u64,
}

impl Health {
    pub(super) fn new(duration_us: u64) -> Result<Self, Failure> {
        if duration_us == 0 {
            return Err(Error::Stats.into());
        }
        let length = duration_us.checked_mul(3).ok_or(Error::Overflow)?;
        // Compute all thresholds just once. At 35% health, 13/20 of
        // the horizon has elapsed. For the strict cut, take the first
        // integer third of a microsecond strictly past that fraction.
        let t = u128::from(length);
        Ok(Self {
            length,
            at_35: (13 * t).div_ceil(20) as u64,
            below_35: (13 * t / 20 + 1) as u64,
            at_20: (4 * t).div_ceil(5) as u64,
        })
    }

    pub(super) fn length(&self) -> u64 {
        self.length
    }

    /// The caller checks the horizon before starting an action.
    pub(super) fn index(&self, elapsed: u64) -> usize {
        if elapsed < self.at_35 {
            0
        } else if elapsed < self.below_35 {
            1
        } else if elapsed < self.at_20 {
            2
        } else {
            3
        }
    }

    /// Earliest elapsed third at which health alone allows Execute.
    pub(super) fn execute_at(&self, build: &Fury) -> u64 {
        if build.entry(MASSACRE).is_some() {
            self.at_35
        } else {
            self.at_20
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn both_thresholds_preserve_equality_for_every_talent_combination() {
        let h = Health::new(120_000_000).unwrap();
        let at = 78_000_000 * 3;
        let low = 96_000_000 * 3;
        assert_eq!(h.length(), 360_000_000);
        assert_eq!(
            [at - 1, at, at + 1, low - 1, low, low + 1].map(|t| h.index(t)),
            [0, 1, 2, 2, 3, 3]
        );
        for (massacre, contempt, expected) in [
            (false, false, [0, 0, 0, 3]),
            (false, true, [0, 0, 2, 3]),
            (true, false, [0, 1, 1, 1]),
            (true, true, [0, 1, 2, 2]),
        ] {
            let mut talents = Vec::new();
            if massacre {
                talents.push((MASSACRE, 1));
            }
            if contempt {
                talents.push((VICIOUS_CONTEMPT, 1));
            }
            let build = Fury::new(&talents).unwrap();
            let threshold = if massacre {
                build.raw(MASSACRE, 2)
            } else {
                20.
            };
            assert_eq!(h.execute_at(&build), if massacre { at } else { low });
            let map = representatives(&build);
            assert_eq!(map, expected);
            for (i, &hp) in HEALTH.iter().enumerate() {
                let same = HEALTH[map[i]];
                assert_eq!(map[map[i]], map[i]);
                assert_eq!(hp <= threshold, same <= threshold);
                assert_eq!(contempt && hp < 35., contempt && same < 35.);
            }
        }
    }

    #[test]
    fn nonintegral_cut_never_creates_a_fictitious_equality_step() {
        for us in 1..=100 {
            let h = Health::new(us).unwrap();
            for elapsed in 0..h.length() {
                let remaining = 100 * (h.length() - elapsed);
                let hp = HEALTH[h.index(elapsed)];
                assert_eq!(hp <= 35., remaining <= 35 * h.length());
                assert_eq!(hp < 35., remaining < 35 * h.length());
                assert_eq!(hp <= 20., remaining <= 20 * h.length());
            }
        }
    }

    #[test]
    fn clock_rejects_empty_or_unrepresentable_durations() {
        assert!(Health::new(0).is_err());
        assert!(Health::new(u64::MAX / 3 + 1).is_err());
        let h = Health::new(u64::MAX / 3).unwrap();
        assert_eq!(h.index(0), 0);
        assert_eq!(h.index(h.length() - 1), 3);
    }
}
