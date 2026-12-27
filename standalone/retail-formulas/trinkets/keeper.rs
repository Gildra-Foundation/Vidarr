//! Keeper's Seething Core on the archived level-90 Slayer (Live 69587).
use crate::Ms;
pub const ITEM: u32 = 270165;
pub const LEVEL: u32 = 321;
pub const CAP: usize = 10;
pub const DRIVER: u64 = 1292065;
pub const RATE: f64 = 6.;
pub const DURATION: Ms = 12000;
// Spell 1292065#1, scaling class -7. Keep fractional points until all
// stacks and the 1292065#2 overlap bonus have been combined.
const HASTE: f64 = 0.44225 * (317.656463623046875 * 0.856210407);

/// Haste rating to add before secondary diminishing returns.
pub fn rating(stacks: usize) -> f64 {
    let mult = if stacks >= 2 { 1.2 } else { 1. };
    (HASTE * stacks.min(CAP) as f64 * mult + 0.001).trunc()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn native_rating_rounds_once_after_the_threshold() {
        let expected = [
            0., 120., 288., 433., 577., 721., 866., 1010., 1154., 1299., 1443.,
        ];
        for (n, v) in expected.iter().enumerate() {
            assert_eq!(rating(n), *v);
        }
        assert_eq!(rating(CAP + 1), expected[CAP]);
    }
}
