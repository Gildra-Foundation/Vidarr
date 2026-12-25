//! Primary attributes on an unenhanced auction item at level 90. The four
//! hybrid fields are already scaled and rounded, before spec conversion.
//! This reproduces the pinned SimC report, not combat model availability.

const MASKS: &[(u16, [u8; 3])] = include!("hybrid_table.rs");

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct ItemAttributes {
    /// Strength, agility, intellect.
    pub fixed: [u32; 3],
    /// AGI/INT, STR/AGI, STR/INT, STR/AGI/INT.
    pub hybrid: [u32; 4],
}

/// AppliedStatsV1 index and amount for SimC's unconditional legacy bonus.
pub(crate) fn socket_bonus(id: u32) -> Option<(usize, u32)> {
    const BONUSES: &[(u32, u8, u8)] = include!("socket_primary_table.rs");
    if id == 0 {
        return Some((0, 0));
    }
    let i = BONUSES.binary_search_by_key(&id, |row| row.0).ok()?;
    let (_, stat, value) = BONUSES[i];
    Some((usize::from(stat), u32::from(value)))
}

impl ItemAttributes {
    /// Match item_t::total_stats in 18428cd, including its unconditional
    /// socket bonus on empty legacy items. Only for a raw, level-90 input.
    /// Unknown bonuses require native resolution.
    pub fn with_simc_socket_bonus(mut self, id: u32) -> Option<Self> {
        let (stat, amount) = socket_bonus(id)?;
        if let Some(i) = [0, 1, 3].iter().position(|&s| s == stat) {
            self.fixed[i] = self.fixed[i].checked_add(amount)?;
        }
        Some(self)
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct NativeConversion([u8; 3]);

impl NativeConversion {
    /// Resolve once per profile. No string lookup or allocation per item.
    pub fn for_spec(spec: u16) -> Option<Self> {
        let i = MASKS.binary_search_by_key(&spec, |row| row.0).ok()?;
        Some(Self(MASKS[i].1))
    }

    /// The unsupported Mistweaver actor discards the universal stat in
    /// 18428cd. Retain the diagnostic value but never infer a combat gain.
    pub fn universal_supported(self) -> bool {
        self.0.iter().any(|mask| mask & 8 != 0)
    }

    pub fn project(self, item: ItemAttributes) -> Option<[u32; 3]> {
        let mut out = item.fixed;
        for (attr, mut mask) in out.iter_mut().zip(self.0) {
            // Some actors discard fixed off-primary stats as well.
            if mask & 0x70 == 0 {
                *attr = 0;
            }
            mask &= 15;
            while mask != 0 {
                *attr = attr.checked_add(item.hybrid[mask.trailing_zeros() as usize])?;
                mask &= mask - 1;
            }
        }
        Some(out)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn legacy_socket_bonus_precedes_actor_filtering() {
        let raw = ItemAttributes {
            fixed: [0; 3],
            hybrid: [0, 0, 3, 0],
        };
        let project = |spec, bonus| {
            NativeConversion::for_spec(spec)?.project(raw.with_simc_socket_bonus(bonus)?)
        };
        assert_eq!(project(66, 4830), Some([4, 0, 0]));
        assert_eq!(project(66, 4831), Some([3, 0, 0]));
        assert_eq!(project(72, 4831), Some([3, 0, 1]));
        assert_eq!(project(72, 0), project(72, 3198));
        assert_eq!(project(72, u32::MAX), None);
        let mut full = raw;
        full.fixed[0] = u32::MAX;
        assert_eq!(full.with_simc_socket_bonus(4830), None);
    }

    #[test]
    fn converts_each_hybrid_component_at_most_once() {
        assert_eq!(MASKS.len(), 40);
        assert!(MASKS.windows(2).all(|pair| pair[0].0 < pair[1].0));
        for &(id, [a, b, c]) in MASKS {
            assert_eq!(a & b | a & c | b & c, 0);
            assert_eq!(a & !31, 0);
            assert_eq!(b & !47, 0);
            assert_eq!(c & !79, 0);
            assert_eq!(
                NativeConversion::for_spec(id)
                    .unwrap()
                    .universal_supported(),
                id != 270
            );
        }
        assert_eq!(NativeConversion::for_spec(0), None);
    }

    #[test]
    fn off_primary_stats_follow_the_actor_rules() {
        let item = ItemAttributes {
            fixed: [5, 6, 7],
            hybrid: [1, 2, 4, 8],
        };
        let project = |spec| NativeConversion::for_spec(spec).unwrap().project(item);
        assert_eq!(project(65), Some([0, 0, 20]));
        assert_eq!(project(66), Some([19, 0, 0]));
        assert_eq!(project(72), Some([19, 6, 7]));
        assert_eq!(project(262), Some([5, 8, 20]));
        assert_eq!(project(263), Some([5, 17, 11]));
        assert_eq!(project(270), Some([5, 9, 11]));
        assert_eq!(project(1480), Some([5, 6, 20]));
        let too_large = ItemAttributes {
            fixed: [u32::MAX, 0, 0],
            ..item
        };
        assert_eq!(
            NativeConversion::for_spec(72).unwrap().project(too_large),
            None
        );
    }
}
