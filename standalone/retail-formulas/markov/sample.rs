//! SplitMix64 for sampled transitions. Batch IDs belong to the calculation
//! and must stay fixed when the number of worker threads changes.

const STEP: u64 = 0x9e37_79b9_7f4a_7c15;
const BLOCK_STEP: u64 = STEP.wrapping_mul(1 << 32);

/// For a fixed seed, the odd increment visits every u64 once. Splitting
/// that cycle into 2^32 blocks gives each batch 2^32 distinct positions.
/// The final conversion to 53 bits can produce repeated floating values.
pub(crate) struct Stream {
    state: u64,
    end: u64,
}

impl Stream {
    pub(crate) fn new(seed: u64, batch: usize) -> Self {
        let id = u32::try_from(batch).expect("batch ID exceeds the SplitMix64 block range");
        let state = seed.wrapping_add(BLOCK_STEP.wrapping_mul(u64::from(id)));
        Self {
            state,
            end: state.wrapping_add(BLOCK_STEP),
        }
    }

    /// Start another calculation immediately after the reserved batches.
    /// Both ranges must fit in one cycle of the stream.
    pub(crate) fn following_seed(seed: u64, reserved: usize, count: usize) -> Option<u64> {
        let start = u32::try_from(reserved).ok()?;
        if reserved as u64 + u32::try_from(count).ok()? as u64 > 1u64 << 32 {
            return None;
        }
        Some(seed.wrapping_add(BLOCK_STEP.wrapping_mul(u64::from(start))))
    }

    /// Uniform on the 2^53 equally spaced points in [0, 1).
    #[inline]
    pub(crate) fn uniform(&mut self) -> f64 {
        assert!(self.state != self.end, "SplitMix64 batch exhausted");
        self.state = self.state.wrapping_add(STEP);
        let mut z = self.state;
        z = (z ^ (z >> 30)).wrapping_mul(0xbf58_476d_1ce4_e5b9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94d0_49bb_1331_11eb);
        z ^= z >> 31;
        // Discard the low bits before conversion so rounding cannot yield 1.
        (z >> 11) as f64 * (1. / (1u64 << 53) as f64)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn confirmation_uses_the_next_disjoint_range_of_batches() {
        let seed = Stream::following_seed(u64::MAX, 17, 4).unwrap();
        for i in 0..4 {
            assert_eq!(
                Stream::new(seed, i).uniform(),
                Stream::new(u64::MAX, 17 + i).uniform()
            );
        }
        assert!(Stream::following_seed(0, 1, u32::MAX as usize).is_some());
        assert!(Stream::following_seed(0, 2, u32::MAX as usize).is_none());
    }

    #[test]
    fn splitmix64_vectors_include_the_jump_to_batch_one() {
        let mut first = Stream::new(0, 0);
        let mut second = Stream::new(0, 1);
        for (x, y) in [
            (0xe220_a839_7b1d_cdaf_u64, 0x4609_3cf9_861e_c2e4_u64),
            (0x6e78_9e6a_a1b9_65f4, 0xe7ff_814e_1d99_a40b),
            (0x06c4_5d18_8009_454f, 0x99ed_b3eb_b4a2_1a15),
        ] {
            assert_eq!(second.uniform() * (1u64 << 53) as f64, (y >> 11) as f64);
            assert_eq!(first.uniform() * (1u64 << 53) as f64, (x >> 11) as f64);
        }
    }

    #[test]
    fn zero_is_reachable_and_the_last_batch_wraps_to_the_first() {
        let seed = 0u64.wrapping_sub(STEP);
        let mut first = Stream::new(seed, 0);
        let mut last = Stream::new(seed, u32::MAX as usize);
        assert_eq!(last.end, first.state);
        assert_eq!(first.uniform(), 0.);
        for _ in 0..1024 {
            assert!((0. ..1.).contains(&last.uniform()));
        }
    }

    #[test]
    #[should_panic(expected = "batch exhausted")]
    fn cannot_read_into_the_next_batch() {
        let mut stream = Stream::new(42, 3);
        stream.state = stream.end.wrapping_sub(STEP);
        stream.uniform();
        stream.uniform();
    }

    #[cfg(target_pointer_width = "64")]
    #[test]
    #[should_panic(expected = "batch ID")]
    fn cannot_alias_batch_zero() {
        Stream::new(42, 1usize << 32);
    }
}
