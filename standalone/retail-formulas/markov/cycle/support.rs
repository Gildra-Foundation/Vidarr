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
