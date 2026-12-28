//! Structural nonzeros of the companion product. Every positive edge
//! contributes irrespective of how small its floating-point mass becomes.
use super::{Error, MAX_LINKS};

#[derive(Clone, Default)]
pub(super) struct Support(Vec<u64>);

impl Support {
    pub fn add(&mut self, i: usize, words: &mut usize) -> Result<bool, Error> {
        let k = i / 64;
        if k >= self.0.len() {
            *words += k + 1 - self.0.len();
            if *words > MAX_LINKS {
                return Err(Error::TooManyStates);
            }
            self.0.resize(k + 1, 0);
        }
        let bit = 1u64 << (i % 64);
        let fresh = self.0[k] & bit == 0;
        self.0[k] |= bit;
        Ok(fresh)
    }

    pub fn indices(&self) -> impl Iterator<Item = usize> + '_ {
        self.0.iter().enumerate().flat_map(|(k, &word)| {
            let mut bits = word;
            std::iter::from_fn(move || {
                if bits == 0 {
                    return None;
                }
                let index = bits.trailing_zeros();
                bits &= bits - 1;
                Some(k * 64 + index as usize)
            })
        })
    }
}

/// Rank of a reachable state among the bits of a particular degree.
/// One word prefix per 64 state ids suffices for any number of marks.
pub(super) struct Ranks<'a> {
    mask: &'a Support,
    prefix: Vec<u32>,
    pub len: usize,
}

impl Support {
    pub fn ranks(&self) -> Ranks<'_> {
        let mut count = 0;
        let prefix = self
            .0
            .iter()
            .map(|word| {
                let previous = count;
                count += word.count_ones();
                previous
            })
            .collect();
        Ranks {
            mask: self,
            prefix,
            len: count as usize,
        }
    }
}

impl Ranks<'_> {
    #[inline]
    pub fn index(&self, id: u32) -> usize {
        let k = id as usize / 64;
        let bit = 1u64 << (id % 64);
        let word = self.mask.0[k];
        debug_assert_ne!(word & bit, 0);
        (self.prefix[k] + (word & (bit - 1)).count_ones()) as usize
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn rank_matches_support_iteration_including_empty_words() {
        let mut mask = Support::default();
        let mut words = 0;
        for i in [256, 0, 511, 61, 64, 63, 0, 200, 299, 235] {
            mask.add(i, &mut words).unwrap();
        }
        let ranks = mask.ranks();
        assert_eq!(ranks.len, 9);
        for (x, id) in mask.indices().enumerate() {
            assert_eq!(ranks.index(id as u32), x);
        }
    }
}
