//! Fury aura deadlines in thirds of a microsecond. They are independent
//! of the GCD at the grant and of every later change in attack speed.
use crate::{
    fury::{rotation::wrath::Wrath, Fury},
    spell, Error, Lifetime, Ms,
};

// Half-open lifetimes and a 500 ms ICD bound the number of unexpired
// grants. Deadly Focus extends Executioner from 12 to 18 seconds. In the
// eight-second Berserk window at most one manual Recklessness can grant
// three stacks on top of a coincident Rampage. Recheck at preparation.
const EXECUTIONER: usize = 36;
const BERSERK: usize = 19;

fn thirds(ms: Ms) -> Result<u32, Error> {
    u32::try_from(ms.checked_mul(3000).ok_or(Error::Overflow)?).map_err(|_| Error::Overflow)
}

#[derive(Clone, Copy, Default)]
struct Grants {
    duration: u32,
    icd: u32,
    cap: u8,
}

impl Grants {
    fn new(aura: u32, driver: u32, duration: Ms, capacity: usize) -> Result<Self, Error> {
        let duration = thirds(duration)?;
        let icd = thirds(
            spell(driver)
                .and_then(|s| s.timing.internal_ms)
                .ok_or(Error::Entry)?,
        )?;
        let cap = u8::try_from(spell(aura).and_then(|s| s.max_stacks).ok_or(Error::Entry)?)
            .map_err(|_| Error::Entry)?;
        if duration == 0 || icd == 0 || cap == 0 || duration.div_ceil(icd) as usize > capacity {
            return Err(Error::Entry);
        }
        Ok(Self { duration, icd, cap })
    }
}

/// A change of haste never modifies these rules.
#[derive(Clone, Copy)]
pub(super) struct Rules {
    executioner: Grants,
    berserk: Grants,
    demise: u8,
    manual: u8,
    lag: u32,
    berserk_delay: u32,
    executioner_delay: u32,
    wrath: u32,
    multiplier: f64,
}

impl Rules {
    pub fn new(build: &Fury) -> Result<Self, Error> {
        let executioner = if let Some(dominance) = build.entry(117411) {
            let executioner = Grants::new(
                445584,
                dominance.talent().spell,
                build.executioner_duration_ms()?,
                EXECUTIONER,
            )?;
            if executioner.cap != 5 {
                return Err(Error::Entry);
            }
            executioner
        } else {
            Grants::default()
        };
        let demise = if build.entry(117385).is_some() && build.entry(112301).is_some() {
            let count = build.raw(117385, 1);
            if !(1. ..=255.).contains(&count) || count.fract() != 0. {
                return Err(Error::Entry);
            }
            count as u8
        } else {
            0
        };
        let (berserk, manual, lag) = if build.berserker_rank()? > 0 {
            let Some(Lifetime::Finite(ms)) = spell(1269349).and_then(|s| s.timing.duration) else {
                return Err(Error::Entry);
            };
            let mut manual = 0;
            if build.entry(112281).is_some() {
                let cast = build.variable_recklessness()?;
                if cast.berserk_stacks > 0 && cast.duration_ms < ms {
                    return Err(Error::Entry);
                }
                manual = cast.berserk_stacks;
            }
            let capacity = BERSERK
                .checked_sub(usize::from(manual))
                .ok_or(Error::Entry)?;
            let berserk = Grants::new(1269349, 1269308, ms, capacity)?;
            let first = spell(184367)
                .ok_or(Error::Entry)?
                .effects
                .iter()
                .find(|e| e.index == 2 && e.trigger == 184707)
                .ok_or(Error::Entry)?;
            (berserk, manual, thirds(Ms::from(first.delay_ms) + 1)?)
        } else {
            (Grants::default(), 0, 0)
        };
        let (wrath, multiplier) = if build.entry(136453).is_some() {
            let w = Wrath::new()?;
            (
                u32::try_from(w.duration_us.checked_mul(3).ok_or(Error::Overflow)?)
                    .map_err(|_| Error::Overflow)?,
                w.multiplier,
            )
        } else {
            (0, 1.)
        };
        Ok(Self {
            executioner,
            berserk,
            demise,
            manual,
            lag,
            berserk_delay: 0,
            executioner_delay: 0,
            wrath,
            multiplier,
        })
    }

    pub fn delays(&mut self, berserk_ms: u8, executioner_ms: u8) -> Result<(), Error> {
        let delay = u32::from(executioner_ms) * 3000;
        // A second successful Strike cannot arrive while the first waits.
        if (self.executioner.icd > 0 && delay >= self.executioner.icd)
            || (self.lag > 0 && self.lag >= self.berserk.icd)
        {
            return Err(Error::Entry);
        }
        self.berserk_delay = u32::from(berserk_ms) * 3000;
        self.executioner_delay = delay;
        Ok(())
    }

    pub fn levels(&self) -> u8 {
        self.berserk.cap
    }
}

// Asynchronous effects with disable_async_expire_events_removal in
// M70 sc_warrior.cpp:8486–8489,8517–8519. Even excess grants expire.
// gaps[0] is the time to the first deadline. Later entries are successive
// differences. Most intervals therefore update only one array element.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
struct Aura<const N: usize> {
    gaps: [u32; N],
    icd: u32,
    used: u8,
    stacks: u8,
}

impl<const N: usize> Default for Aura<N> {
    fn default() -> Self {
        Self {
            gaps: [0; N],
            icd: 0,
            used: 0,
            stacks: 0,
        }
    }
}

impl<const N: usize> Aura<N> {
    fn apply(&mut self, rules: Grants, count: u8) -> Result<(), Error> {
        let n = usize::from(self.used);
        if n + usize::from(count) > N || count > rules.cap {
            return Err(Error::Stats);
        }
        // Unused entries are zero. A manual packet has as many equal
        // deadlines as stacks, with all but the first gap already zero.
        let last = self.gaps[..n].iter().sum::<u32>();
        self.gaps[n] = rules.duration.checked_sub(last).ok_or(Error::Stats)?;
        self.used += count;
        self.stacks = (self.stacks + count).min(rules.cap);
        Ok(())
    }

    fn advance(&mut self, mut dt: u32) {
        self.icd = self.icd.saturating_sub(dt);
        if self.used == 0 {
            return;
        }
        if self.gaps[0] > dt {
            self.gaps[0] -= dt;
            return;
        }
        let n = usize::from(self.used);
        let mut due = 0;
        while due < n && self.gaps[due] <= dt {
            dt -= self.gaps[due];
            due += 1;
        }
        self.stacks = self.stacks.saturating_sub(due as u8);
        // buff.cpp:2254,2897. At zero stacks even the overflow timers
        // disappear. The triggering ICD and independent strike history stay.
        if self.stacks == 0 {
            self.gaps[..n].fill(0);
            self.used = 0;
        } else {
            self.gaps.copy_within(due..n, 0);
            self.gaps[0] -= dt;
            self.gaps[n - due..n].fill(0);
            self.used -= due as u8;
        }
    }
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, PartialOrd, Ord)]
pub(super) struct Timers {
    executioner: Aura<EXECUTIONER>,
    berserk: Aura<BERSERK>,
    wrath: u32,
    pending: u32,
    packet: u8,
    strike_delay: u32,
    failures: u8,
    strikes: u8,
}

impl Timers {
    pub fn executioner(&self) -> u8 {
        self.executioner.stacks
    }
    pub fn berserk(&self) -> u8 {
        self.berserk.stacks
    }
    pub fn wrath(&self, rules: &Rules) -> f64 {
        if self.wrath > 0 {
            rules.multiplier
        } else {
            1.
        }
    }
    pub fn ready(&self) -> bool {
        self.executioner.icd == 0
    }
    pub fn failures(&self) -> u8 {
        self.failures
    }

    /// Use the same outcome that priced the impact. For a two-hand group
    /// the first success blocks the other hand. A blocked attempt has no
    /// effect on failures. Return the forced Sudden Death grant, if any.
    pub fn strike(&mut self, rules: &Rules, attempts: u8, proc: bool) -> Result<bool, Error> {
        if attempts == 0 || !self.ready() {
            return Ok(false);
        }
        if !proc {
            self.failures = self.failures.checked_add(attempts).ok_or(Error::Overflow)?;
            return Ok(false);
        }
        // Dominance has its own ICD (sc_warrior.cpp:1695–1702).
        // It blocks the next hand immediately, even when the Executioner
        // stack cannot yet affect the other hand of the current Execute.
        self.executioner.icd = rules.executioner.icd;
        self.strike_delay = rules.executioner_delay;
        if self.strike_delay == 0 {
            self.executioner.apply(rules.executioner, 1)?;
        }
        self.failures = 0;
        if rules.demise == 0 {
            return Ok(false);
        }
        self.strikes = (self.strikes + 1) % rules.demise;
        Ok(self.strikes == 0)
    }

    // M70 buff.cpp:2138–2174,2208. Equal-duration grants arriving
    // before the first application share one deadline. The ICD starts
    // on application. Rampage triggers one millisecond after the hit.
    fn request(&mut self, rules: &Rules, count: u8, offset: u32) -> Result<(), Error> {
        if count == 0 || self.berserk.icd > offset {
            return Ok(());
        }
        if self.pending > 0 {
            if offset < self.pending {
                self.packet = self.packet.checked_add(count).ok_or(Error::Overflow)?;
            }
            // Otherwise the earlier packet already started its ICD.
            return Ok(());
        }
        self.pending = offset + rules.berserk_delay;
        if self.pending == 0 {
            self.berserk.apply(rules.berserk, count)?;
            self.berserk.icd = rules.berserk.icd;
        } else {
            self.packet = count;
        }
        Ok(())
    }

    pub fn manual(&mut self, rules: &Rules) -> Result<(), Error> {
        self.request(rules, rules.manual, 0)
    }

    pub fn rampage(&mut self, rules: &Rules) -> Result<(), Error> {
        if rules.lag == 0 {
            return Ok(());
        }
        self.request(rules, 1, rules.lag)
    }

    /// Execute refreshes Wrath after both hands and reads Executioner
    /// without removing stacks, including on Sudden Death consumption.
    pub fn execute(&mut self, rules: &Rules) {
        self.wrath = rules.wrath;
    }

    /// Only changes to live bonuses require a cut. The ICD is checked
    /// directly at each actual contact, including ready-at-equality.
    pub fn next_change(&self) -> Option<u64> {
        [
            self.executioner.gaps[0],
            self.berserk.gaps[0],
            self.wrath,
            self.pending,
            self.strike_delay,
        ]
        .into_iter()
        .filter(|&t| t != 0)
        .min()
        .map(u64::from)
    }

    pub fn advance(&mut self, rules: &Rules, thirds: u64) -> Result<(), Error> {
        let dt = thirds.min(u64::from(u32::MAX)) as u32;
        let delay = self.strike_delay;
        self.strike_delay = delay.saturating_sub(dt);
        if delay != 0 && delay <= dt {
            self.executioner.advance(delay);
            self.executioner.apply(rules.executioner, 1)?;
            self.executioner.advance(dt - delay);
        } else {
            self.executioner.advance(dt);
        }
        self.wrath = self.wrath.saturating_sub(dt);
        let lag = self.pending;
        self.pending = lag.saturating_sub(dt);
        if lag != 0 && lag <= dt {
            self.berserk.advance(lag);
            self.berserk
                .apply(rules.berserk, std::mem::take(&mut self.packet))?;
            self.berserk.icd = rules.berserk.icd;
            self.berserk.advance(dt - lag);
        } else {
            self.berserk.advance(dt);
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    const SECOND: u64 = 3_000_000;
    const ICD: u64 = SECOND / 2;

    fn full() -> Rules {
        let b = Fury::new(&[
            (117411, 1),
            (117385, 1),
            (112301, 1),
            (136075, 1),
            (136453, 1),
            (112281, 1),
            (137004, 1),
            (137003, 2),
            (137002, 1),
        ])
        .unwrap();
        Rules::new(&b).unwrap()
    }

    #[test]
    fn strike_readiness_and_forced_grant_cross_arbitrary_intervals() {
        let r = full();
        let mut t = Timers::default();
        assert!(!t.strike(&r, 2, false).unwrap());
        assert_eq!(t.failures(), 2);
        assert!(!t.strike(&r, 1, true).unwrap());
        assert_eq!((t.executioner(), t.failures()), (1, 0));
        t.advance(&r, ICD - 1).unwrap();
        assert!(!t.ready());
        assert!(!t.strike(&r, 2, false).unwrap());
        assert_eq!(t.failures(), 0);
        t.advance(&r, 1).unwrap();
        assert!(t.ready());
        assert!(!t.strike(&r, 2, true).unwrap());
        t.advance(&r, 18 * SECOND - ICD - 1).unwrap();
        assert_eq!(t.executioner(), 2);
        assert_eq!(t.next_change(), Some(1));
        t.advance(&r, 1).unwrap();
        assert_eq!(t.executioner(), 1);
        t.advance(&r, ICD).unwrap();
        assert_eq!(t.executioner(), 0);
        assert!(t.strike(&r, 1, true).unwrap());
        t.execute(&r);
        assert_eq!(t.executioner(), 1);
    }

    #[test]
    fn overflow_expirations_drop_stacks_even_after_a_late_grant() {
        let r = full();
        let mut t = Timers::default();
        for n in 1..=36 {
            t.strike(&r, 1, true).unwrap();
            assert_eq!(t.executioner(), n.min(5));
            t.advance(&r, ICD).unwrap();
        }
        // Exactly 18 s, first expiration removed despite overflow.
        assert_eq!(t.executioner(), 4);
        t.strike(&r, 1, true).unwrap();
        t.advance(&r, 5 * ICD - 1).unwrap();
        assert_eq!(t.executioner(), 1);
        t.advance(&r, 1).unwrap();
        assert_eq!(t.executioner(), 0);
        assert_eq!(t.next_change(), None);
        t.strike(&r, 1, true).unwrap();
        t.advance(&r, ICD).unwrap();
        assert_eq!(t.executioner(), 1);
    }

    #[test]
    fn delayed_grants_coalesce_before_the_berserk_icd_but_not_the_strike_icd() {
        let mut r = full();
        r.delays(30, 30).unwrap();
        let mut t = Timers::default();
        t.manual(&r).unwrap();
        t.rampage(&r).unwrap();
        t.strike(&r, 1, true).unwrap();
        assert!(!t.ready());
        assert_eq!(t.next_change(), Some(90_000));
        let mut whole = t;
        t.advance(&r, 89_999).unwrap();
        assert_eq!((t.berserk(), t.executioner()), (0, 0));
        t.advance(&r, 1).unwrap();
        assert_eq!((t.berserk(), t.executioner()), (4, 1));
        t.advance(&r, ICD - 90_000).unwrap();
        assert!(t.ready());
        t.rampage(&r).unwrap();
        whole.advance(&r, ICD).unwrap();
        assert_eq!(whole, t);
        t.advance(&r, 8 * SECOND - ICD + 89_999).unwrap();
        assert_eq!(t.berserk(), 4);
        t.advance(&r, 1).unwrap();
        assert_eq!(t.berserk(), 0);
    }

    #[test]
    fn manual_and_delayed_packets_share_icd_and_expire_at_the_exact_cut() {
        let r = full();
        assert_eq!(r.levels(), 10);
        let mut t = Timers::default();
        t.manual(&r).unwrap();
        t.rampage(&r).unwrap();
        t.advance(&r, ICD - 3000).unwrap();
        assert_eq!(t.berserk(), 3);
        t.rampage(&r).unwrap();
        assert_eq!(t.next_change(), Some(3000));
        let mut whole = t;
        t.advance(&r, 2999).unwrap();
        assert_eq!(t.berserk(), 3);
        t.advance(&r, 1).unwrap();
        assert_eq!(t.berserk(), 4);
        t.advance(&r, 8 * SECOND - ICD).unwrap();
        assert_eq!(t.berserk(), 1);
        whole.advance(&r, 8 * SECOND - ICD + 3000).unwrap();
        assert_eq!(whole, t);
        assert_eq!(t.next_change(), Some(ICD));
        t.advance(&r, ICD).unwrap();
        assert_eq!(t, Timers::default());
    }

    #[test]
    fn berserk_overflow_preserves_the_original_three_stack_drop() {
        let r = full();
        let mut t = Timers::default();
        t.manual(&r).unwrap();
        for _ in 0..10 {
            t.advance(&r, 750 * 3000 - 3000).unwrap();
            t.rampage(&r).unwrap();
            t.advance(&r, 3000).unwrap();
        }
        assert_eq!(t.berserk(), 10);
        t.advance(&r, ICD).unwrap();
        assert_eq!(t.berserk(), 7);
        t.advance(&r, u64::MAX).unwrap();
        assert_eq!(t, Timers::default());
    }

    #[test]
    fn wrath_is_refreshed_by_execute_and_checked_at_each_rampage_impact() {
        let r = full();
        let mut t = Timers::default();
        assert_eq!(t.wrath(&r), 1.);
        t.execute(&r);
        t.advance(&r, 4 * SECOND - 1).unwrap();
        t.execute(&r);
        t.advance(&r, 3_100_000 * 3).unwrap();
        t.rampage(&r).unwrap();
        assert_eq!(t.wrath(&r), 1.1);
        t.advance(&r, 900_000 * 3 - 1).unwrap();
        assert_eq!(t.wrath(&r), 1.1);
        assert_eq!(t.next_change(), Some(1));
        t.advance(&r, 1).unwrap();
        assert_eq!(t.wrath(&r), 1.);
    }

    #[test]
    fn absent_drivers_never_issue_bonus_grants() {
        for extra in [112301, 117385] {
            let b = Fury::new(&[(117411, 1), (extra, 1)]).unwrap();
            let r = Rules::new(&b).unwrap();
            let mut t = Timers::default();
            t.manual(&r).unwrap();
            t.rampage(&r).unwrap();
            t.execute(&r);
            assert_eq!(t, Timers::default());
            assert_eq!(r.levels(), 0);
            for _ in 0..3 {
                assert!(!t.strike(&r, 1, true).unwrap());
                t.advance(&r, ICD).unwrap();
            }
            assert_eq!(t.next_change(), Some(12 * SECOND - 3 * ICD));
        }
    }
}
