//! Finite support of a single direct attack, measured in thirds of a μs.
//! M70 Rampage #3 and #4 both use +900 ms. Only this pair can cross
//! the minimum 750 ms GCD. Its damage uses the terms at that contact.
use super::{Action, Error};

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub(super) enum Impact {
    Tail,
    Second,
    Last,
    Whirl(usize),
}

#[derive(Clone, Copy)]
pub(super) struct Layout {
    second: u64,
    last: u64,
    whirl: [u64; 2],
}

impl Layout {
    pub fn new(rampage: [u64; 4], ww: [u64; 6]) -> Result<Self, Error> {
        let [zero, second, third, last] = rampage;
        let [a, b, c, d, e, f] = ww;
        if zero != 0
            || second == 0
            || second >= 750_000
            || third != last
            || last <= second
            || last >= 1_500_000
            || a != 0
            || b != 0
            || c == 0
            || c != d
            || d >= e
            || e != f
            || f >= 750_000
        {
            return Err(Error::Entry);
        }
        Ok(Self {
            second: 3 * second,
            last: 3 * last,
            whirl: [3 * c, 3 * e],
        })
    }

    pub fn split(
        self,
        tail: u64,
        action: Option<Action>,
        duration: u64,
    ) -> Result<(Cuts, u64), Error> {
        let mut cuts = Cuts::default();
        let mut carry = tail.saturating_sub(duration);
        if tail != 0 && tail <= duration {
            cuts.add(tail, Impact::Tail);
        }
        match action {
            Some(Action::Rampage) => {
                if duration < self.second || carry != 0 {
                    return Err(Error::Stats);
                }
                cuts.add(self.second, Impact::Second);
                if self.last <= duration {
                    cuts.add(self.last, Impact::Last);
                } else {
                    carry = self.last - duration;
                }
            }
            Some(Action::Whirlwind) => {
                if duration < self.whirl[1] {
                    return Err(Error::Stats);
                }
                for (i, t) in self.whirl.into_iter().enumerate() {
                    cuts.add(t, Impact::Whirl(2 + 2 * i));
                }
            }
            _ => (),
        }
        Ok((cuts, carry))
    }
}

#[derive(Clone, Copy, Default)]
pub(super) struct Cuts {
    // At most an incoming pair and two new offsets. Incoming precedes
    // newly scheduled impacts at equality.
    items: [Option<(u64, Impact)>; 3],
    count: usize,
}

impl Cuts {
    fn add(&mut self, time: u64, impact: Impact) {
        let mut i = self.count;
        while i > 0 && self.items[i - 1].unwrap().0 > time {
            self.items[i] = self.items[i - 1];
            i -= 1;
        }
        self.items[i] = Some((time, impact));
        self.count += 1;
    }

    pub fn get(&self, index: usize) -> Option<(u64, Impact)> {
        self.items.get(index).copied().flatten()
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn layout() -> Layout {
        Layout::new(
            [0, 300000, 900000, 900000],
            [0, 0, 200000, 200000, 400000, 400000],
        )
        .unwrap()
    }
    #[test]
    fn both_late_hands_cross_together_and_the_older_pair_resolves_first() {
        for gcd in [750000, 850000, 899999, 900000, 900001, 1200000] {
            let (now, left) = layout().split(0, Some(Action::Rampage), 3 * gcd).unwrap();
            assert_eq!(now.get(0), Some((900000, Impact::Second)));
            assert_eq!(
                now.get(1),
                (gcd >= 900000).then_some((2700000, Impact::Last))
            );
            let (next, again) = layout()
                .split(left, Some(Action::Rampage), 2250000)
                .unwrap();
            assert_eq!(again, 450000);
            if gcd < 900000 {
                assert_eq!(next.get(0), Some((3 * (900000 - gcd), Impact::Tail)));
            }
            assert_eq!(
                next.get(usize::from(gcd < 900000)),
                Some((900000, Impact::Second))
            );
        }
    }

    #[test]
    fn short_wait_retains_the_residual_without_an_extra_hit() {
        let (wait, left) = layout().split(450000, None, 449999).unwrap();
        assert_eq!(wait.get(0), None);
        assert_eq!(left, 1);
        let (next, remaining) = layout()
            .split(left, Some(Action::Whirlwind), 2250000)
            .unwrap();
        assert_eq!(remaining, 0);
        assert_eq!(next.get(0), Some((1, Impact::Tail)));
        assert_eq!(next.get(1), Some((600000, Impact::Whirl(2))));
        assert_eq!(next.get(2), Some((1200000, Impact::Whirl(4))));
        assert_eq!(next.get(3), None);
    }
}
