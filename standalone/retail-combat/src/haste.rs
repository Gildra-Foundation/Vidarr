//! Changes to duration multipliers on already scheduled events.
//! Do not retime GCDs or casts which snapshot at their start.
use crate::{Error, Ms};

#[derive(Clone, Copy, Debug)]
pub struct Change {
    old: f64,
    new: f64,
}

impl Change {
    pub fn new(old: f64, new: f64) -> Result<Self, Error> {
        if [old, new, new / old]
            .into_iter()
            .any(|m| !m.is_finite() || m <= 0.)
        {
            return Err(Error::Duration);
        }
        Ok(Self { old, new })
    }

    fn adjust(self, now: Ms, due: Ms, swing: bool) -> Result<Ms, Error> {
        if due <= now || self.old == self.new {
            return Ok(due);
        }
        let remaining = (due - now) as f64;
        // attack.cpp multiplies a timespan then divides it. cooldown.cpp
        // multiplies the timespan by a single ratio. Each timespan truncates.
        let delay = if swing {
            (remaining * self.new).trunc() / self.old
        } else {
            remaining * (self.new / self.old)
        };
        if delay >= Ms::MAX as f64 {
            return Err(Error::Duration);
        }
        now.checked_add(delay as Ms).ok_or(Error::Duration)
    }
    pub fn cooldown(self, now: Ms, due: Ms) -> Result<Ms, Error> {
        self.adjust(now, due, false)
    }
    pub fn swing(self, now: Ms, due: Ms) -> Result<Ms, Error> {
        self.adjust(now, due, true)
    }
}

#[test]
fn violent_euphoria_live_trace() {
    let (a, b) = (0.9925558312655086, 0.8630920271873989);
    let gain = Change::new(a, b).unwrap();
    let loss = Change::new(b, a).unwrap();
    assert_eq!(gain.cooldown(3972, 7445), Ok(6992));
    assert_eq!(gain.swing(3972, 7146), Ok(6731));
    assert_eq!(gain.swing(3972, 7231), Ok(6805));
    assert_eq!(loss.swing(11972, 12945), Ok(13090));
    assert_eq!(loss.swing(11972, 13019), Ok(13175));
    assert_eq!(loss.cooldown(104467, 106846), Ok(107202));
    // Charge event #1858 is at 104674. Initial ready includes a 1 ms queue guard.
    assert_eq!(loss.cooldown(104467, 104674), Ok(104705));
    assert_eq!(loss.cooldown(80, 40), Ok(40));
    assert_eq!(loss.swing(80, 80), Ok(80));
    assert!(Change::new(0., 1.).is_err());
    assert!(Change::new(1., f64::NAN).is_err());
    assert!(Change::new(1., 3.)
        .unwrap()
        .cooldown(Ms::MAX - 1, Ms::MAX)
        .is_err());
}
