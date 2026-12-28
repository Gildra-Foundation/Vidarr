//! A single refreshable aura for both charges. Its age is stored in
//! unhasted milliseconds on the same lattice as the shared cooldown.
//! Convert cumulative age once, so different partitions of the same
//! elapsed time cannot produce different states by rounding.
use crate::{Error, Ms};

#[derive(Clone, Copy, Default, PartialEq, Eq, PartialOrd, Ord, Hash, Debug)]
pub(super) struct Stacks {
    pub count: u8,
    pub age: u16,
}

impl Stacks {
    /// buff.cpp:2242,2532. Reapplying at the cap refreshes duration.
    pub fn grant(&mut self, cap: u8) -> bool {
        self.age = 0;
        let waste = self.count == cap;
        self.count += u8::from(!waste);
        waste
    }

    pub fn spend(&mut self) -> Result<(), Error> {
        self.count = self.count.checked_sub(1).ok_or(Error::Entry)?;
        if self.count == 0 {
            self.age = 0;
        }
        Ok(())
    }

    pub fn remains(self, duration_us: u64, elapsed: impl Fn(Ms) -> u64) -> u64 {
        if self.count == 0 {
            0
        } else {
            duration_us.saturating_sub(elapsed(self.age.into()))
        }
    }

    /// Return the number of expired stacks and the active time in seconds.
    pub fn hold(
        &mut self,
        duration_us: u64,
        delta: Ms,
        elapsed: impl Fn(Ms) -> u64,
    ) -> Result<(u8, f64), Error> {
        if self.count == 0 {
            return Ok((0, 0.));
        }
        let age = u64::from(self.age) + delta;
        let seconds = self.remains(duration_us, &elapsed).min(elapsed(delta)) as f64 / 1e6;
        if elapsed(age) >= duration_us {
            let expired = self.count;
            *self = Self::default();
            Ok((expired, seconds))
        } else {
            self.age = age.try_into().map_err(|_| Error::Overflow)?;
            Ok((0, seconds))
        }
    }
}
