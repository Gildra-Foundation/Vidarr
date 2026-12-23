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
