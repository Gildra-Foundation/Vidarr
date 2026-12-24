//! Asynchronous stacks with a fixed lifetime and ordered activations.
//! The cap limits the visible count. An application at the cap still
//! schedules expiration, without cancelling the oldest expiration.
//! See buff_t::bump with disable_async_expire_events_removal in Live SimC.
use crate::{Error, Ms};
use std::collections::VecDeque;

#[derive(Clone, Copy, Debug)]
pub struct StackRule {
    cap: u16,
    duration: Ms,
}
impl StackRule {
    pub fn new(cap: u16, duration: Ms) -> Result<Self, Error> {
        if cap == 0 || duration == 0 {
            return Err(Error::Duration);
        }
        Ok(Self { cap, duration })
    }
    pub fn start(self) -> TimedStacks {
        TimedStacks {
            rule: self,
            clock: 0,
            active: 0,
            uptime: 0,
            expires: VecDeque::new(),
            pending: VecDeque::new(),
        }
    }
}

pub struct TimedStacks {
    rule: StackRule,
    clock: Ms,
    active: u16,
    uptime: Ms,
    expires: VecDeque<Ms>,
    pending: VecDeque<Ms>,
}

impl TimedStacks {
    /// Queue the effective activation time, including aura latency.
    pub fn schedule(&mut self, time: Ms) -> Result<(), Error> {
        if time < self.clock || self.pending.back().is_some_and(|&last| time < last) {
            return Err(Error::NonAdvancing);
        }
        time.checked_add(self.rule.duration)
            .ok_or(Error::Duration)?;
        self.pending.push_back(time);
        Ok(())
    }

    /// Distinguish an aura application (including capped refreshes) from expiry.
    pub fn next_application(&self) -> Option<Ms> {
        self.pending.front().copied()
    }

    pub fn next_event(&self) -> Option<Ms> {
        self.pending
            .front()
            .into_iter()
            .chain(self.expires.front())
            .copied()
            .min()
    }

    fn account(&mut self, time: Ms) {
        if self.active > 0 {
            self.uptime += time - self.clock;
        }
        self.clock = time;
    }

    /// Intervals are half open. Resolve an expiry before a simultaneous gain.
    pub fn advance(&mut self, time: Ms) -> Result<u16, Error> {
        if time < self.clock {
            return Err(Error::NonAdvancing);
        }
        while let Some(t) = self.next_event().filter(|&t| t <= time) {
            self.account(t);
            if self.expires.front() == Some(&t) {
                self.expires.pop_front();
                self.active -= 1;
                // SimC cancels outstanding expirations when the buff ends.
                if self.active == 0 {
                    self.expires.clear();
                }
            } else {
                self.pending.pop_front();
                self.active = self.active.saturating_add(1).min(self.rule.cap);
                self.expires.push_back(t + self.rule.duration);
            }
        }
        self.account(time);
        Ok(self.active)
    }
    pub fn active(&self) -> u16 {
        self.active
    }
    pub fn uptime(&self) -> Ms {
        self.uptime
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn executioner_live_activation_and_expiration() {
        let mut state = StackRule::new(5, 12000).unwrap().start();
        state.schedule(13068).unwrap();
        state.schedule(16971).unwrap();
        for (t, n) in [(13039, 0), (13068, 1), (16971, 2), (25068, 1), (28971, 0)] {
            assert_eq!(state.advance(t), Ok(n));
        }
        assert_eq!(state.uptime(), 15903);
    }
    #[test]
    fn overflow_and_reactivation() {
        let mut s = StackRule::new(2, 10).unwrap().start();
        for t in [1, 3, 6, 12, 22, 25] {
            s.schedule(t).unwrap();
        }
        for (t, n) in [
            (6, 2),
            (11, 1),
            (12, 2),
            (13, 1),
            (16, 0),
            (22, 1),
            (25, 2),
            (35, 0),
        ] {
            assert_eq!(s.advance(t), Ok(n));
        }
        assert_eq!(s.uptime(), 28);
        assert!(s.schedule(34).is_err());
        assert!(s.advance(34).is_err());
        assert!(s.schedule(Ms::MAX).is_err());
    }
    #[test]
    fn adjacent_windows_and_delayed_schedule() {
        let mut s = StackRule::new(1, 100).unwrap().start();
        s.schedule(100).unwrap();
        assert!(s.schedule(90).is_err());
        s.schedule(200).unwrap();
        assert_eq!(s.advance(250), Ok(1));
        assert_eq!(s.uptime(), 150);
        assert_eq!(s.next_event(), Some(300));
    }
}

#[test]
fn applications_are_distinct_from_expiration() {
    let mut timer = StackRule::new(1, 200).unwrap().start();
    timer.schedule(25).unwrap();
    timer.schedule(150).unwrap();
    assert_eq!(timer.next_application(), Some(25));
    timer.advance(25).unwrap();
    assert_eq!(timer.next_application(), Some(150));
    timer.advance(150).unwrap();
    assert_eq!(timer.next_application(), None);
    assert!(timer.next_event().is_some());
}
