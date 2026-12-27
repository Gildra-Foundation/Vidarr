//! Shared timing for raid effects. Durations and magnitudes come from the
//! pinned spell catalog. Actors decide which clocks consume each effect.
use crate::{spell, Error, Lifetime};
use retail_combat::Ms;

#[derive(Clone, Copy, Default)]
pub struct Raid {
    pub bloodlust: Option<Bloodlust>,
}

#[derive(Clone, Copy)]
pub struct Bloodlust {
    start: Ms,
    end: Ms,
    pub(crate) factor: f64,
}

impl Bloodlust {
    /// An actual activation time, after any trigger conditions were resolved.
    pub fn at(start: Ms) -> Result<Self, Error> {
        let s = spell(2825).ok_or(Error::Entry)?;
        let Some(Lifetime::Finite(duration)) = s.timing.duration else {
            return Err(Error::Entry);
        };
        // 856 is A_HASTE_ALL. The other effect (857) changes visual scale.
        let haste = s
            .effects()
            .find(|e| e.effect.id == 856)
            .ok_or(Error::Entry)?
            .raw();
        if duration == 0 || !haste.is_finite() || haste <= 0. {
            return Err(Error::Entry);
        }
        let end = start
            .checked_add(duration)
            .filter(|v| *v < Ms::MAX)
            .ok_or(Error::Overflow)?;
        Ok(Self {
            start,
            end,
            factor: 1. + haste / 100.,
        })
    }

    pub fn active(self, now: Ms) -> bool {
        (self.start..self.end).contains(&now)
    }

    pub fn next_boundary(self, now: Ms) -> Option<Ms> {
        if now < self.start {
            Some(self.start)
        } else if now < self.end {
            Some(self.end)
        } else {
            None
        }
    }

    pub fn start(self) -> Ms {
        self.start
    }
}

#[test]
fn bloodlust_uses_only_haste_in_its_actual_window() {
    let b = Bloodlust::at(5_000).unwrap();
    assert_eq!(b.factor, 1.3);
    assert_eq!(b.next_boundary(0), Some(5_000));
    assert!(!b.active(4_999));
    assert!(b.active(5_000));
    assert_eq!(b.next_boundary(5_000), Some(45_000));
    assert!(b.active(44_999));
    assert!(!b.active(45_000));
    assert_eq!(b.next_boundary(45_000), None);
    assert!(Bloodlust::at(Ms::MAX - 39_999).is_err());
}
