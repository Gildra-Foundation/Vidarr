//! Small, allocation-free queue for overlapping delayed spell impacts.
//! Newest equal-time events precede older ones in storage so popping the
//! tail yields FIFO order. Never discard an impact on overflow.
use crate::{Error, Ms};

pub struct Pending<T: Copy, const N: usize> {
    entries: [Option<(Ms, T)>; N],
    len: usize,
}
impl<T: Copy, const N: usize> Default for Pending<T, N> {
    fn default() -> Self {
        Self {
            entries: [None; N],
            len: 0,
        }
    }
}
impl<T: Copy, const N: usize> Pending<T, N> {
    pub fn schedule(&mut self, at: Ms, payload: T) -> Result<(), Error> {
        if self.len == N {
            return Err(Error::Unavailable);
        }
        let mut i = self.len;
        while i > 0 && self.entries[i - 1].unwrap().0 <= at {
            self.entries[i] = self.entries[i - 1];
            i -= 1;
        }
        self.entries[i] = Some((at, payload));
        self.len += 1;
        Ok(())
    }
    pub fn next_event(&self) -> Option<Ms> {
        self.len.checked_sub(1).map(|i| self.entries[i].unwrap().0)
    }
    pub fn pop_due(&mut self, now: Ms) -> Result<Option<T>, Error> {
        match self.next_event() {
            Some(t) if now > t => Err(Error::NonAdvancing),
            Some(t) if now == t => {
                self.len -= 1;
                Ok(self.entries[self.len].take().map(|(_, value)| value))
            }
            _ => Ok(None),
        }
    }
}

#[test]
fn overlapping_casts_keep_late_hits_in_original_order() {
    let mut pending = Pending::<_, 6>::default();
    for at in [0, 750] {
        for (i, delay) in [0, 300, 900, 900].into_iter().enumerate() {
            pending.schedule(at + delay, (at, i)).unwrap();
        }
        assert_eq!(pending.pop_due(at), Ok(Some((at, 0))));
        if at == 0 {
            assert_eq!(pending.pop_due(300), Ok(Some((0, 1))));
        }
    }
    for (time, cast, index) in [
        (900, 0, 2),
        (900, 0, 3),
        (1050, 750, 1),
        (1650, 750, 2),
        (1650, 750, 3),
    ] {
        assert_eq!(pending.next_event(), Some(time));
        assert_eq!(pending.pop_due(time - 1), Ok(None));
        assert_eq!(pending.pop_due(time), Ok(Some((cast, index))));
    }
    assert_eq!(pending.next_event(), None);
}
#[test]
fn overflow_and_skipped_hits_are_errors() {
    let mut p = Pending::<_, 1>::default();
    p.schedule(4, 8).unwrap();
    assert_eq!(p.schedule(3, 10), Err(Error::Unavailable));
    assert_eq!(p.pop_due(5), Err(Error::NonAdvancing));
    assert_eq!(p.pop_due(4), Ok(Some(8)));
}
