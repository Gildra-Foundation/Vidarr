//! Duration rules for the variable Fury law. A single time unit is
//! one third of a microsecond in both modes. Integer arithmetic here is
//! for duration conversion, not a bucket for decisions or buff lifetimes.
use super::{Error, Point, SlayerPoll, Speed};

const MS: u64 = 3000;

#[derive(Clone, Copy, PartialEq, Eq, Debug, Default)]
pub struct SlayerTiming {
    /// M70 timespan operations truncate positive durations to milliseconds.
    /// The default retains sub-ms progress and exact cooldown to GCD ratios.
    pub whole_ms: bool,
    /// How early an action may be selected. Damage always waits for readiness.
    pub queue_ms: u8,
    /// Deterministic response time following a nonzero GCD.
    pub lag_ms: u8,
    /// How to resume foreground choices after a lock or idle interval.
    pub poll: SlayerPoll,
    /// Asynchronous stacking auras. Zero applies at the original trigger.
    pub berserk_ms: u8,
    pub executioner_ms: u8,
    pub frenzy_ms: u8,
}

impl SlayerTiming {
    /// Nominal M70 inputs. Deterministic delays approximate the distributed
    /// queue, retry and aura times. The default retains the ideal clock.
    /// sim.cpp:1422–1427,1490, player.cpp:344–351, buff.cpp:777–784.
    pub const M70_FIXED: Self = Self {
        whole_ms: true,
        queue_ms: 250,
        lag_ms: 5,
        poll: SlayerPoll::FixedMs(100),
        berserk_ms: 30,
        executioner_ms: 30,
        frenzy_ms: 30,
    };

    /// Retain the distribution of retry times where the next choice is
    /// sensitive to the phase of the lock. Other delays remain nominal.
    pub const M70: Self = Self {
        poll: SlayerPoll::Distributed,
        ..Self::M70_FIXED
    };

    pub(super) fn gcd_us(self, speed: Speed) -> u64 {
        let h = speed.attack_haste;
        if self.whole_ms {
            (1500. * h).max(750.) as u64 * 1000
        } else {
            (1_500_000. * h).round().max(750000.) as u64
        }
    }

    pub(super) fn cooldown(self, ms: u64, speed: Speed) -> u64 {
        if self.whole_ms {
            (ms as f64 * speed.attack_haste) as u64 * MS
        } else {
            ms * (1_500_000. * speed.attack_haste).round() as u64 / 500
        }
    }

    pub(super) fn ready_debt(self, ms: u64, recharge: u64, speed: Speed) -> u64 {
        if self.whole_ms && recharge > 0 {
            (ms / recharge) * self.cooldown(recharge, speed)
        } else {
            self.cooldown(ms, speed)
        }
    }

    pub(super) fn rescale(
        self,
        x: &mut Point,
        old: Speed,
        new: Speed,
        recharge: u64,
    ) -> Result<(), Error> {
        if !self.whole_ms {
            let (hands, [bt, execute, debt, clap]) = old.rescale(
                new,
                x.hands,
                [x.s.bt, x.s.execute, x.s.debt, x.thunder.clap],
            )?;
            x.hands = hands;
            x.s.bt = bt;
            x.s.execute = execute;
            x.s.debt = debt;
            x.thunder.clap = clap;
            return Ok(());
        }
        // attack.cpp:335–352. Multiplication and division each return a
        // timespan. Using a single ratio can change the next white contact.
        if old.swing_time != new.swing_time {
            for hand in &mut x.hands {
                let product = ((*hand / MS) as f64 * new.swing_time).trunc();
                *hand = (product / old.swing_time) as u64 * MS;
            }
        }
        if old.attack_haste != new.attack_haste {
            // cooldown.cpp:209–246. Only the running charge is rescaled.
            // Every spare full charge gets its own fresh rounded duration.
            x.last_charge = false;
            let ratio = new.attack_haste / old.attack_haste;
            let scale = |t: u64| ((t / MS) as f64 * ratio) as u64 * MS;
            x.s.bt = scale(x.s.bt);
            x.thunder.clap = scale(x.thunder.clap);
            x.s.execute = scale(x.s.execute);
            if x.s.debt > 0 {
                let full = self.cooldown(recharge, old);
                let later = (x.s.debt - 1).checked_div(full).ok_or(Error::Stats)?;
                x.s.debt = scale(x.s.debt - later * full) + later * self.cooldown(recharge, new);
            }
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn speed(haste: f64) -> Speed {
        Speed {
            attack_haste: haste,
            swing_time: haste,
            swing_damage: 1.,
        }
    }

    #[test]
    fn integer_cooldown_can_outlast_three_global_cooldowns() {
        let c = SlayerTiming {
            whole_ms: true,
            ..Default::default()
        };
        let speed = speed(1. / 1.14);
        assert_eq!(c.gcd_us(speed), 1_315_000);
        assert_eq!(c.cooldown(4500, speed), 3947 * MS);
        let fine = SlayerTiming::default();
        assert_eq!(fine.cooldown(4500, speed), 9 * fine.gcd_us(speed));
    }

    #[test]
    fn rescale_rounds_the_incomplete_charge_and_each_full_recharge_separately() {
        let c = SlayerTiming {
            whole_ms: true,
            ..Default::default()
        };
        let mut x = Point::default();
        x.hands = [50 * MS, MS];
        x.s.bt = 1001 * MS;
        x.s.execute = 1003 * MS;
        x.s.debt = (1001 + 2 * 4800) * MS;
        let old = speed(0.8);
        let next = speed(0.7139);
        c.rescale(&mut x, old, next, 6000).unwrap();
        assert_eq!(x.hands, [43 * MS, 0]);
        assert_eq!(x.s.bt, 893 * MS);
        assert_eq!(x.s.execute, 895 * MS);
        assert_eq!(x.s.debt, (893 + 2 * 4283) * MS);
        assert_eq!(c.ready_debt(12000, 6000, next), 2 * 4283 * MS);
    }
}
