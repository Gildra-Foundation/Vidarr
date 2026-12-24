//! Sequential recharge with dynamic haste. All aliases of a spell share one pool.
//! Calling advance at an event boundary processes due completions first.
use crate::{Error, Ms};

#[derive(Clone, Debug)]
pub struct Pool {
    capacity: u16,
    available: u16,
    interval: Ms,
    now: Ms,
    next: Option<Ms>,
}

impl Pool {
    pub fn new(capacity: u16, interval: Ms) -> Result<Self, Error> {
        if capacity == 0 || interval == 0 {
            return Err(Error::Duration);
        }
        Ok(Self {
            capacity,
            available: capacity,
            interval,
            now: 0,
            next: None,
        })
    }
    pub fn advance(&mut self, now: Ms) -> Result<(), Error> {
        if now < self.now {
            return Err(Error::NonAdvancing);
        }
        if let Some(t) = self.next.filter(|&t| t <= now) {
            let due = 1 + (now - t) / self.interval;
            if due >= u64::from(self.capacity - self.available) {
                self.available = self.capacity;
                self.next = None;
            } else {
                self.next = Some(
                    t.checked_add(due.checked_mul(self.interval).ok_or(Error::Duration)?)
                        .ok_or(Error::Duration)?,
                );
                self.available += due as u16;
            }
        }
        self.now = now;
        Ok(())
    }
    /// Advance to the change first. Preserve partial progress using the
    /// exact rate ratio, then use the new interval for subsequent charges.
    pub fn retime(&mut self, change: crate::haste::Change, interval: Ms) -> Result<(), Error> {
        if interval == 0 {
            return Err(Error::Duration);
        }
        if let Some(t) = self.next {
            let due = change.cooldown(self.now, t)?;
            self.next = Some(due);
        }
        self.interval = interval;
        self.advance(self.now)
    }
    pub fn available(&self) -> u16 {
        self.available
    }
    pub fn fractional(&self) -> f64 {
        let progress = self
            .next
            .map_or(0., |t| 1. - (t - self.now) as f64 / self.interval as f64);
        f64::from(self.available) + progress
    }
    pub fn next_recharge(&self) -> Option<Ms> {
        self.next
    }
    pub fn spend(&mut self) -> Result<(), Error> {
        if self.available == 0 {
            return Err(Error::Unavailable);
        }
        if self.next.is_none() {
            self.next = Some(self.now.checked_add(self.interval).ok_or(Error::Duration)?);
        }
        self.available -= 1;
        Ok(())
    }
    /// Apply a flat cooldown reduction after advance(now). Excess progress
    /// rolls into the next recharge, but cannot be banked at full capacity.
    pub fn reduce(&mut self, amount: Ms) -> Result<(), Error> {
        let Some(next) = self.next else { return Ok(()) };
        let remaining = next - self.now;
        if amount < remaining {
            self.next = Some(next - amount);
            return Ok(());
        }
        let excess = amount - remaining;
        let extra = excess / self.interval;
        let missing = self.capacity - self.available;
        if extra >= u64::from(missing - 1) {
            self.refund(missing);
        } else {
            let delay = self.interval - excess % self.interval;
            self.next = Some(self.now.checked_add(delay).ok_or(Error::Duration)?);
            self.available += 1 + extra as u16;
        }
        Ok(())
    }
    /// Returning one charge to an empty two-charge pool keeps its existing timer.
    pub fn refund(&mut self, count: u16) {
        self.available = self.available.saturating_add(count).min(self.capacity);
        if self.available == self.capacity {
            self.next = None;
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn shared_timer_and_partial_refund() {
        let mut p = Pool::new(2, 7940).unwrap();
        p.advance(1490).unwrap();
        p.spend().unwrap();
        p.advance(5965).unwrap();
        p.spend().unwrap();
        assert_eq!(p.spend(), Err(Error::Unavailable));
        p.refund(1);
        p.advance(7458).unwrap();
        p.spend().unwrap();
        assert_eq!(p.next_recharge(), Some(9430));
        p.advance(8950).unwrap();
        p.refund(2);
        assert_eq!(p.next_recharge(), None);
        p.advance(11933).unwrap();
        p.spend().unwrap();
        p.advance(13425).unwrap();
        p.spend().unwrap();
        p.advance(19873).unwrap();
        assert_eq!(p.available(), 1);
        assert_eq!(p.next_recharge(), Some(27813));
    }
    #[test]
    fn skip_boundaries_and_validate_clock() {
        let mut p = Pool::new(4, 100).unwrap();
        for _ in 0..4 {
            p.spend().unwrap();
        }
        p.advance(250).unwrap();
        assert_eq!(p.fractional(), 2.5);
        p.advance(400).unwrap();
        assert_eq!(p.fractional(), 4.);
        assert_eq!(p.advance(399), Err(Error::NonAdvancing));
        p.advance(Ms::MAX).unwrap();
        assert_eq!(p.spend(), Err(Error::Duration));
        assert_eq!(p.available(), 4);
        assert!(Pool::new(0, 100).is_err());
        assert!(Pool::new(1, 0).is_err());
    }
}

#[test]
fn rate_change_does_not_restart_the_pool() {
    let mut p = Pool::new(3, 1000).unwrap();
    for _ in 0..3 {
        p.spend().unwrap();
    }
    p.advance(400).unwrap();
    p.retime(crate::haste::Change::new(1., 0.5).unwrap(), 500)
        .unwrap();
    assert_eq!(p.next_recharge(), Some(700));
    assert_eq!(p.fractional(), 0.4);
    p.advance(700).unwrap();
    assert_eq!(p.available(), 1);
    assert_eq!(p.next_recharge(), Some(1200));
    p.advance(1199).unwrap();
    p.retime(crate::haste::Change::new(0.5, 0.25).unwrap(), 250)
        .unwrap();
    assert_eq!(p.available(), 2);
    assert_eq!(p.next_recharge(), Some(1449));
    p.advance(1449).unwrap();
    assert_eq!(p.available(), 3);
}

#[test]
fn flat_reduction_carries_over_across_charges() {
    let mut p = Pool::new(3, 10000).unwrap();
    p.reduce(Ms::MAX).unwrap();
    for _ in 0..3 {
        p.spend().unwrap();
    }
    p.advance(6500).unwrap();
    p.reduce(2000).unwrap();
    assert_eq!(p.next_recharge(), Some(8000));
    p.reduce(12000).unwrap();
    assert_eq!(p.available(), 2);
    assert_eq!(p.next_recharge(), Some(16000));
    p.reduce(9500).unwrap();
    assert_eq!(p.available(), 3);
    assert_eq!(p.next_recharge(), None);
    p.spend().unwrap();
    p.reduce(Ms::MAX).unwrap();
    assert_eq!(p.available(), 3);
}
