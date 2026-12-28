//! Burst of Power shares Lightning Strike parents with Avatar of the Storm.
//! Keep the conditional two-bolt grant and subsequent consumption in the
//! physical state, since both affect later Bloodthirst availability.
use super::{stacks::Stacks, BurstOfPower, Failure, Ms, Reward, TERMS};
use crate::{markov, Error};

#[derive(Clone, Copy, Default, Debug, PartialEq)]
pub struct PowerRates {
    /// Successful applications, including refreshes. Each grants two stacks.
    pub procs_per_second: f64,
    pub consumed_per_second: f64,
    pub wasted_per_second: f64,
    pub expired_per_second: f64,
    pub uptime: f64,
    /// Gross gain, before resource overflow.
    pub rage_per_second: f64,
}

impl PowerRates {
    pub(super) fn from_rewards(
        r: &[f64; TERMS],
        power: Option<BurstOfPower>,
    ) -> Result<Self, Failure> {
        let v = Self {
            procs_per_second: r[Reward::PowerGrants as usize],
            consumed_per_second: r[Reward::PowerConsumed as usize],
            wasted_per_second: r[Reward::PowerWasted as usize],
            expired_per_second: r[Reward::PowerExpired as usize],
            uptime: r[Reward::PowerUptime as usize],
            rage_per_second: r[Reward::PowerRage as usize],
        };
        let granted = v.procs_per_second * power.map_or(0., |p| f64::from(p.max_stacks));
        if (granted - v.consumed_per_second - v.wasted_per_second - v.expired_per_second).abs()
            > 1e-8
            || v.consumed_per_second
                > r[Reward::BloodthirstPerSecond as usize]
                    + r[Reward::BloodbathPerSecond as usize]
                    + 1e-8
            || !(0. ..=1. + 1e-8).contains(&v.uptime)
        {
            return Err(markov::Error::InvalidLaw.into());
        }
        Ok(v)
    }
}

#[derive(Clone, Copy, Default)]
pub(super) struct Branch {
    pub next: Stacks,
    pub probability: f64,
    pub(super) granted: bool,
    wasted: u8,
    expired: u8,
    seconds: f64,
}

impl Branch {
    pub fn write(&self, rewards: &mut [f64; TERMS]) {
        rewards[Reward::PowerGrants as usize] = f64::from(self.granted);
        rewards[Reward::PowerWasted as usize] = f64::from(self.wasted);
        rewards[Reward::PowerExpired as usize] = f64::from(self.expired);
        rewards[Reward::PowerUptime as usize] = self.seconds;
    }
}

pub(super) fn branches(
    power: Option<BurstOfPower>,
    before: Stacks,
    consume: bool,
    bolts: u8,
    delta: Ms,
    elapsed: impl Fn(Ms) -> u64,
) -> Result<[Branch; 2], Error> {
    let mut rows = [
        Branch {
            probability: 1.,
            next: before,
            ..Default::default()
        },
        Branch::default(),
    ];
    let Some(power) = power else {
        return Ok(rows);
    };
    if consume {
        // Neither Bloodthirst nor Bloodbath is a Lightning Strike parent.
        if bolts != 0 {
            return Err(Error::Entry);
        }
        rows[0].next.spend()?;
    }
    let p = power.trigger_probability(bolts)?;
    if p > 0. {
        rows[0].probability = 1. - p;
        rows[1] = Branch {
            probability: p,
            granted: true,
            // set_initial_stack_to_max_stack grants the cap on every
            // success. All previously held stacks are excess grants.
            wasted: before.count,
            next: Stacks {
                count: power.max_stacks,
                age: 0,
            },
            ..Default::default()
        };
    }
    for row in &mut rows {
        (row.expired, row.seconds) = row.next.hold(power.duration_ms * 1000, delta, &elapsed)?;
    }
    Ok(rows)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::fury::Fury;
    #[test]
    fn double_bolts_refresh_once_and_expiry_counts_only_unspent_charges() {
        let fury = Fury::new(&[(117400, 1), (117404, 1)]).unwrap();
        let power = Some(fury.burst_of_power(false).unwrap());
        let before = Stacks {
            count: 2,
            age: 14_500,
        };
        let elapsed = |ms| ms * 1000;
        let [miss, refresh] = branches(power, before, false, 2, 1500, elapsed).unwrap();
        assert_eq!(
            (miss.next, miss.expired, miss.seconds),
            (Stacks::default(), 2, 0.5)
        );
        assert_eq!(
            refresh.next,
            Stacks {
                count: 2,
                age: 1500
            }
        );
        assert_eq!(refresh.wasted, 2);
        assert!((refresh.probability - 0.2775).abs() < 1e-12);
        let [spend, _] = branches(power, before, true, 0, 1500, elapsed).unwrap();
        assert_eq!((spend.expired, spend.seconds), (1, 0.5));
        let [next, _] = branches(power, refresh.next, true, 0, 1500, elapsed).unwrap();
        assert_eq!(
            next.next,
            Stacks {
                count: 1,
                age: 3000
            }
        );
        let [last, _] = branches(power, next.next, true, 0, 1500, elapsed).unwrap();
        assert_eq!(
            (last.next, last.expired, last.seconds),
            (Stacks::default(), 0, 0.)
        );
        assert!(branches(power, next.next, true, 1, 1500, elapsed).is_err());
    }
}
