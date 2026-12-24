//! Per-target periodic timers for extended, rolling and pandemic effects.
use super::{Error, Ms};

#[derive(Debug, Clone)]
pub struct ExtendedTicks {
    interval: Ms,
    duration: Ms,
    next: Option<Ms>,
    end: Ms,
}
impl ExtendedTicks {
    pub fn new(interval: Ms, duration: Ms) -> Result<Self, Error> {
        if interval == 0 || duration == 0 || duration % interval != 0 {
            return Err(Error::Duration);
        }
        Ok(Self {
            interval,
            duration,
            next: None,
            end: 0,
        })
    }
    pub fn next_tick(&self) -> Option<Ms> {
        self.next
    }
    /// Process an already due tick before refreshing at the same time.
    pub fn apply(&mut self, now: Ms) -> Result<(), Error> {
        if self.next.is_some_and(|t| t <= now) {
            return Err(Error::NonAdvancing);
        }
        let end = self
            .end
            .max(now)
            .checked_add(self.duration)
            .ok_or(Error::Duration)?;
        if self.next.is_none() {
            self.next = Some(now + self.interval)
        }
        self.end = end;
        Ok(())
    }
    pub fn consume(&mut self, now: Ms) -> Result<bool, Error> {
        match self.next {
            Some(t) if t < now => Err(Error::NonAdvancing),
            Some(t) if t == now => {
                self.next = if t == self.end {
                    None
                } else {
                    Some(t + self.interval)
                };
                Ok(true)
            }
            _ => Ok(false),
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn refresh_keeps_cadence_and_adds_all_ticks() {
        let mut dot = ExtendedTicks::new(3000, 6000).unwrap();
        dot.apply(0).unwrap();
        assert!(dot.consume(3000).unwrap());
        dot.apply(4466).unwrap();
        assert!(dot.consume(6000).unwrap());
        dot.apply(8932).unwrap();
        for t in [9000, 12000, 15000, 18000] {
            assert_eq!(dot.next_tick(), Some(t));
            assert!(dot.consume(t).unwrap());
        }
        assert_eq!(dot.next_tick(), None);
        dot.apply(93786).unwrap();
        assert_eq!(dot.next_tick(), Some(96786));
    }
    #[test]
    fn reject_partial_and_missed_ticks() {
        assert!(ExtendedTicks::new(0, 1000).is_err());
        assert!(ExtendedTicks::new(3000, 4000).is_err());
        let mut dot = ExtendedTicks::new(1000, 2000).unwrap();
        dot.apply(0).unwrap();
        assert_eq!(dot.apply(1000), Err(Error::NonAdvancing));
        assert_eq!(dot.consume(1001), Err(Error::NonAdvancing));
    }
}

/// Periodic hits with a fixed end time and an immediate first hit.
/// Actors control which actions it locks and whether swings continue.
#[derive(Clone, Copy, Debug)]
pub struct PulseTrain {
    next: Ms,
    interval: Ms,
    end: Ms,
    finished: bool,
}

impl PulseTrain {
    pub fn new(first: Ms, interval: Ms, count: u32) -> Result<Self, Error> {
        if interval == 0 || count == 0 {
            return Err(Error::Duration);
        }
        let span = interval
            .checked_mul(u64::from(count - 1))
            .ok_or(Error::Duration)?;
        let end = first.checked_add(span).ok_or(Error::Duration)?;
        Ok(Self {
            next: first,
            interval,
            end,
            finished: false,
        })
    }

    /// Keep the scheduled tick. Future gaps follow the new interval,
    /// with a final hit at the original deadline even for a short gap.
    pub fn set_interval(&mut self, interval: Ms) -> Result<(), Error> {
        if interval == 0 {
            return Err(Error::Duration);
        }
        self.interval = interval;
        Ok(())
    }

    pub fn next_tick(&self) -> Option<Ms> {
        (!self.finished).then_some(self.next)
    }

    pub fn consume(&mut self, now: Ms) -> Result<bool, Error> {
        if self.finished || now < self.next {
            return Ok(false);
        }
        if now > self.next {
            return Err(Error::NonAdvancing);
        }
        self.finished = now == self.end;
        if !self.finished {
            self.next = now + self.interval.min(self.end - now);
        }
        Ok(true)
    }
}

#[test]
fn fixed_count_preserves_first_and_last_hits() {
    let mut train = PulseTrain::new(0, 887, 5).unwrap();
    for time in [0, 887, 1774, 2661, 3548] {
        assert_eq!(train.next_tick(), Some(time));
        assert!(train.consume(time).unwrap());
        assert!(!train.consume(time).unwrap());
    }
    assert_eq!(train.next_tick(), None);
    assert!(PulseTrain::new(Ms::MAX, 1, 2).is_err());
    assert!(PulseTrain::new(0, 1, 0).is_err());
    assert!(PulseTrain::new(0, 0, 1).is_err());
    assert_eq!(
        PulseTrain::new(123, 1, 1).unwrap().consume(124),
        Err(Error::NonAdvancing)
    );
}

#[test]
fn live_bladestorm_haste_changes_preserve_deadline() {
    let mut pulses = PulseTrain::new(0, 993, 5).unwrap();
    for at in [0, 993, 1986, 2849, 3712, 3972] {
        assert_eq!(pulses.next_tick(), Some(at));
        assert!(pulses.consume(at).unwrap());
        if at == 993 {
            pulses.set_interval(863).unwrap();
        }
    }
    assert_eq!(pulses.next_tick(), None);
    let mut slow = PulseTrain::new(92155, 465, 8).unwrap();
    for i in 0..8 {
        if i == 6 {
            slow.set_interval(474).unwrap();
        }
        assert!(slow.consume(92155 + 465 * i).unwrap());
    }
    assert_eq!(slow.next_tick(), None);
    assert_eq!(slow.set_interval(0), Err(Error::Duration));
}

/// Rolling effects distribute unspent tick weight across the next tick and
/// a fresh duration. Pandemic refreshes carry time, including partial ticks.
#[derive(Clone, Copy, Debug)]
pub enum Refresh {
    Rolling,
    Pandemic,
}

#[derive(Clone, Debug)]
pub struct RefreshedTicks {
    policy: Refresh,
    interval: Ms,
    duration: Ms,
    full: Option<Ms>,
    scheduled: Ms,
    end: Ms,
    weight: f64,
}
impl RefreshedTicks {
    pub fn new(policy: Refresh, interval: Ms, duration: Ms) -> Result<Self, Error> {
        if interval == 0 || duration == 0 || duration % interval != 0 {
            return Err(Error::Duration);
        }
        Ok(Self {
            policy,
            interval,
            duration,
            full: None,
            scheduled: interval,
            end: 0,
            weight: 1.,
        })
    }
    pub fn next_tick(&self) -> Option<Ms> {
        self.full.map(|t| t.min(self.end))
    }
    pub fn apply(&mut self, now: Ms) -> Result<(), Error> {
        if self.next_tick().is_some_and(|t| t <= now) {
            return Err(Error::NonAdvancing);
        }
        let mut end = now.checked_add(self.duration).ok_or(Error::Duration)?;
        if let Some(full) = self.full {
            match self.policy {
                Refresh::Rolling => {
                    end = full.checked_add(self.duration).ok_or(Error::Duration)?;
                    let left = 1 + (self.end - full) / self.interval;
                    let count = self.duration / self.interval;
                    self.weight = (left as f64 * self.weight + count as f64) / (count as f64 + 1.);
                }
                Refresh::Pandemic => {
                    let cap = self.duration / 10 * 3 + self.duration % 10 * 3 / 10;
                    end = end
                        .checked_add((self.end - now).min(cap))
                        .ok_or(Error::Duration)?;
                }
            }
        } else {
            self.scheduled = self.interval;
            self.full = Some(now.checked_add(self.interval).ok_or(Error::Duration)?);
            self.weight = 1.;
        }
        self.end = end;
        Ok(())
    }
    /// Change the cadence for the next unscheduled pandemic tick.
    /// A refresh keeps the pending tick and its original partial weight.
    pub fn set_cadence(&mut self, interval: Ms) -> Result<(), Error> {
        if interval == 0 || !matches!(self.policy, Refresh::Pandemic) {
            return Err(Error::Duration);
        }
        self.interval = interval;
        Ok(())
    }
    pub fn consume(&mut self, now: Ms) -> Result<Option<f64>, Error> {
        let Some(t) = self.next_tick() else {
            return Ok(None);
        };
        if t < now {
            return Err(Error::NonAdvancing);
        }
        if t > now {
            return Ok(None);
        }
        let full = self.full.unwrap();
        let scheduled = self.scheduled;
        self.scheduled = self.interval;
        self.full = if now == self.end {
            None
        } else {
            Some(now.checked_add(self.interval).ok_or(Error::Duration)?)
        };
        Ok(Some(
            self.weight * ((scheduled - (full - now)) as f64 / scheduled as f64),
        ))
    }
}

#[test]
fn rolling_preserves_remaining_damage() {
    let mut dot = RefreshedTicks::new(Refresh::Rolling, 1000, 6000).unwrap();
    dot.apply(0).unwrap();
    for t in [1000, 2000] {
        assert_eq!(dot.consume(t), Ok(Some(1.)))
    }
    dot.apply(2134).unwrap();
    for i in 3..=9 {
        assert_eq!(dot.consume(i * 1000), Ok(Some(10. / 7.)))
    }
    assert_eq!(dot.next_tick(), None);
    dot.apply(9500).unwrap();
    assert_eq!(dot.consume(10500), Ok(Some(1.)));
}
#[test]
fn pandemic_refresh_during_final_partial_interval() {
    let mut dot = RefreshedTicks::new(Refresh::Pandemic, 2000, 6000).unwrap();
    dot.apply(0).unwrap();
    dot.apply(1000).unwrap();
    assert_eq!(dot.apply(2000), Err(Error::NonAdvancing));
    for t in [2000, 4000, 6000, 8000] {
        assert_eq!(dot.consume(t), Ok(Some(1.)))
    }
    assert_eq!(dot.next_tick(), Some(8800));
    dot.apply(8200).unwrap();
    for t in [10000, 12000, 14000] {
        assert_eq!(dot.consume(t), Ok(Some(1.)))
    }
    assert_eq!(dot.consume(14800), Ok(Some(0.4)));
    assert_eq!(dot.next_tick(), None);
}

#[test]
fn pandemic_haste_changes_only_unscheduled_ticks() {
    let mut t = RefreshedTicks::new(Refresh::Pandemic, 3000, 6000).unwrap();
    assert_eq!(t.set_cadence(0), Err(Error::Duration));
    t.apply(0).unwrap();
    t.set_cadence(2000).unwrap();
    assert_eq!(t.consume(3000), Ok(Some(1.)));
    assert_eq!(t.next_tick(), Some(5000));
    assert_eq!(t.consume(5000), Ok(Some(1.)));
    t.set_cadence(500).unwrap();
    assert_eq!(t.consume(6000), Ok(Some(0.5)));
    assert_eq!(t.next_tick(), None);
}
