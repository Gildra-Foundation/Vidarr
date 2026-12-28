//! Cooldown tolerance admits a pending action, never an early reward.
//! Retain only the selected spell. The existing hand, bleed, aura and
//! resource law still runs while we wait for its current deadline.
use super::{Action, Error, Failure, Point, Reward, SlayerPoll, Speed, View};

const MS: u64 = 3000;

impl View<'_> {
    fn blow_delay(&self, x: &Point, speed: Speed) -> u64 {
        let ready = self.model(x).strikes.ready_debt;
        let cutoff = self.law.timing.ready_debt(ready, self.law.recharge, speed);
        let left = x.s.debt.saturating_sub(cutoff);
        // cooldown.cpp:439–451 sets ready to first recharge + 1 ms when
        // consuming the last charge. Subsequent haste rescaling clears it.
        if left > 0 && x.last_charge {
            left + MS
        } else {
            left
        }
    }

    fn delay(&self, x: &Point, a: Action) -> u64 {
        match a {
            Action::Bloodthirst | Action::Bloodbath => x.s.bt,
            Action::CrushingBlow | Action::RagingBlow => self.blow_delay(x, self.law.speed(x)),
            Action::Recklessness => x.cooldown,
            Action::Execute => x.s.execute,
            Action::OdynsFury => u64::from(x.s.odyn),
            Action::Bladestorm => x.spin.cd,
            Action::StormBolt => x.spin.bolt,
            _ => 0,
        }
    }

    pub(super) fn pending_delay(&self, x: &Point) -> u64 {
        x.queued.map_or(u64::MAX, |a| self.delay(x, a))
    }

    fn valid(&self, x: &Point, a: Action) -> bool {
        // action.cpp:111–146 revalidates availability and the target, not
        // the APL condition which originally selected the spell.
        let m = self.model(x);
        match a {
            Action::CrushingBlow | Action::Bloodbath => m.replaced,
            Action::RagingBlow | Action::Bloodthirst => !m.replaced,
            Action::Execute => {
                (m.execute_health || x.sd.stacks() > 0)
                    && m.execute.is_some_and(|e| x.s.rage >= e[0].minimum_cost)
            }
            _ => true,
        }
    }

    pub(super) fn decide(
        &self,
        x: &mut Point,
        r: &mut Reward,
    ) -> Result<(Option<Action>, u64), Failure> {
        let timing = self.law.timing;
        let window = u64::from(timing.queue_ms) * MS;
        let retry = match timing.poll {
            SlayerPoll::AtDeadline => 0,
            SlayerPoll::FixedMs(ms) => u64::from(ms) * MS,
            SlayerPoll::Distributed | SlayerPoll::Mean => 100 * MS,
        };
        let queued = x.queued.take();
        if let Some(a) = queued {
            let left = self.delay(x, a);
            if left > 0 {
                x.queued = queued;
                return Ok((None, left));
            }
            if !self.valid(x, a) {
                return Ok((None, retry.max(MS)));
            }
        }
        let queued = queued.filter(|a| *a != Action::Recklessness);
        if queued.is_none() && x.cooldown <= window && x.spin.remaining == 0 {
            let phase = self.phases(x);
            if let Some(cast) = phase.cast() {
                if x.cooldown > 0 {
                    x.queued = Some(Action::Recklessness);
                    return Ok((None, x.cooldown));
                }
                phase.activate(&mut x.s)?;
                x.reck = MS * cast.duration_ms;
                x.cooldown = MS * cast.cooldown_ms;
                x.auras.manual(&self.law.auras)?;
                r.casts = 1.;
            }
        }
        let m = self.model(x);
        let speed = self.law.speed(x);
        let gcd = timing.gcd_us(speed);
        let duration = 3 * gcd + u64::from(timing.lag_ms) * MS;
        let blade = self.slayer.and_then(|s| s.levels[x.level()].blade.as_ref());
        let action = if let Some(a) = queued {
            a
        } else if x.spin.remaining > 0 {
            let bolt = blade.ok_or(Error::Entry)?.bolt.is_some();
            if bolt && x.spin.bolt <= window {
                Action::StormBolt
            } else {
                if matches!(timing.poll, SlayerPoll::Distributed | SlayerPoll::Mean) {
                    // There is no intervening GCD. Stop at the first new
                    // choice, including the opening of a Bolt queue window.
                    let wait = if bolt {
                        x.spin.remaining.min(x.spin.bolt - window)
                    } else {
                        x.spin.remaining
                    };
                    return Ok((None, wait));
                }
                let mut wait = duration.min(x.spin.remaining);
                if bolt {
                    wait = wait.min(x.spin.bolt - window);
                }
                return Ok((
                    None,
                    if retry == 0 {
                        wait
                    } else {
                        wait.div_ceil(retry) * retry
                    },
                ));
            }
        } else {
            let mut s = x.s;
            s.sd.stacks = x.sd.stacks();
            s.debt = if self.blow_delay(x, speed) <= window {
                0
            } else {
                m.strikes.ready_debt + 1
            };
            s.bt = s.bt.saturating_sub(window);
            s.execute = s.execute.saturating_sub(window);
            s.odyn = s.odyn.saturating_sub(window as u32);
            m.choose_timed(
                s,
                None,
                blade.map(|_| x.spin.cd),
                (self.hp.length() - x.elapsed) as f64 / 3e6,
                gcd,
                window,
            )?
            .ok_or(Error::Entry)?
        };
        if window > 0 {
            let wait = self.delay(x, action);
            if wait > 0 {
                x.queued = Some(action);
                return Ok((None, wait));
            }
        }
        Ok((Some(action), duration))
    }
}
