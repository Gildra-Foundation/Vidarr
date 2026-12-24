//! Whole-tick DOT_EXTEND effects. Other refresh rules and partial ticks
//! need separate policies. An actor owns one instance per target and spell.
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
