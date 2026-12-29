//! Cooldown tolerance admits a pending action, never an early reward.
//! Retain only the selected spell. The existing hand, bleed, aura and
//! resource law still runs while we wait for its current deadline.
use super::{Action, Error, Failure, Point, Reward, SlayerPoll, Speed, View};

const MS: u64 = 3000;

impl View<'_> {
    fn blow_delay(&self, x: &Point, speed: Speed) -> u64 {
        let ready = self.model(x).strikes.ready_debt;
        let cutoff = self.law.timing.ready_debt(ready, self.law.recharge, speed);
        // A final charge queues at recharge + 1 ms (cooldown.cpp:439–451).
        // Recharge makes a fresh choice ready, but leaves an existing
        // appointment alone (cooldown.cpp:32–66, action.cpp:2161–2168).
        // A haste change can reschedule it and clears last_charge.
        let guard = x.last_charge && (x.s.debt > cutoff || x.queued.is_some());
        x.s.debt.saturating_sub(if guard {
            cutoff.saturating_sub(MS)
        } else {
            cutoff
        })
    }

    fn delay(&self, x: &Point, a: Action) -> u64 {
        match a {
            Action::Bloodthirst | Action::Bloodbath => x.s.bt,
            Action::CrushingBlow | Action::RagingBlow => self.blow_delay(x, self.law.speed(x)),
            Action::Recklessness => x.cooldown,
            Action::Avatar => x.thunder.avatar_cd,
            Action::ThunderClap | Action::ThunderBlast => x.thunder.clap,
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

    // The single-target Thane list has no unconditional filler. While
    // idle, skip only retries which are certain to find the same empty
    // list. A white contact can supply the missing rage, a speed change
    // can move a deadline, and a queue can open before its spell is ready.
    fn idle(&self, x: &Point, speed: Speed, window: u64) -> u64 {
        let queue = |t: u64| t.saturating_sub(window);
        let mut wait = queue(x.s.bt.min(self.blow_delay(x, speed)));
        let execute = self.h.phases[self.h.map[3]].phases.up.execute;
        if execute.is_some_and(|e| x.s.rage >= e[0].minimum_cost) {
            let gate = if x.sd.stacks() > 0 {
                0
            } else {
                // Health eligibility itself is never queueable.
                self.hp
                    .execute_at(self.h.map[1] == 1)
                    .saturating_sub(x.elapsed)
            };
            wait = wait.min(gate.max(queue(x.s.execute)));
        }
        // Avatar expiry can only postpone Thunder readiness. The interval
        // rescales recharge there. Don't redraw a retry just for that boundary.
        for t in [
            queue(x.cooldown),
            queue(x.racial.next(self.law.racial, x.reck)),
            // Blood Fury expiry only changes damage. The sweep prices
            // contacts there without adding a decision or a new draw.
            if self.law.racial == crate::fury::racial::RacialAction::Berserking {
                x.racial.live(self.law.racial)
            } else {
                0
            },
            queue(x.thunder.avatar_cd),
            if self.model(x).thunder_ready(x.s) {
                queue(x.thunder.clap)
            } else {
                0
            },
            u64::from(x.thunder.blast_left),
            queue(u64::from(x.s.odyn)),
            x.hands[0],
            x.hands[1],
            x.s.enrage_thirds(),
            x.speed.next_change().unwrap_or(0),
            x.frenzy_pending,
            x.tail,
        ] {
            if t > 0 {
                wait = wait.min(t);
            }
        }
        match self.law.timing.poll {
            SlayerPoll::FixedMs(ms) if ms > 0 => {
                let retry = u64::from(ms) * MS;
                wait.div_ceil(retry) * retry
            }
            _ => wait,
        }
    }

    fn valid(&self, x: &Point, a: Action) -> bool {
        // action.cpp:111–146 revalidates availability and the target, not
        // the APL condition which originally selected the spell.
        let m = self.model(x);
        match a {
            Action::CrushingBlow | Action::Bloodbath => m.replaced,
            Action::ThunderClap => x.s.blast.count == 0 && m.thunder_ready(x.s),
            Action::ThunderBlast => x.s.blast.count > 0 && m.thunder_ready(x.s),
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
            // Invalidated actions on either tree need exactly one poll.
            // The first row of the renewal table is the one-poll law.
            SlayerPoll::Distributed | SlayerPoll::Mean => MS,
        };
        let queued = x.queued;
        if let Some(a) = queued {
            let left = self.delay(x, a);
            if left > 0 {
                return Ok((None, left));
            }
            x.queued = None;
            if !self.valid(x, a) {
                return Ok((None, retry.max(MS)));
            }
        }
        if queued.is_none() {
            if let Some(wait) = self.racial(x, r, window)? {
                return Ok((None, wait));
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
                let _grant = phase.activate(&mut x.s)?;
                #[cfg(feature = "slayer-audit")]
                {
                    r.audit.raw_rage += _grant[0];
                    r.audit.wasted_rage += _grant[1];
                }
                x.reck = MS * cast.duration_ms;
                x.cooldown = MS * cast.cooldown_ms;
                if cast.snap_induction {
                    self.law.thunder.grant(x, 1);
                }
                x.auras.manual(&self.law.auras)?;
                r.casts = 1.;
                if let Some(wait) = self.racial(x, r, window)? {
                    return Ok((None, wait));
                }
            }
        }
        // Thane checks Recklessness before Avatar, both at zero GCD.
        // A cooldown already in the queue resolves before a fresh choice.
        let queued = queued.filter(|a| *a != Action::Avatar);
        if queued.is_none() && x.thunder.avatar_cd <= window {
            if let Some(cast) = self.law.thunder.manual {
                if x.thunder.avatar_cd > 0 {
                    x.queued = Some(Action::Avatar);
                    return Ok((None, x.thunder.avatar_cd));
                }
                r.gain(x, self.model(x), Default::default(), cast.rage)?;
                self.law.thunder.activate(x, cast, timing)?;
                r.avatars = 1.;
                if let Some(wait) = self.racial(x, r, window)? {
                    return Ok((None, wait));
                }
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
            match m.choose_timed(
                s,
                None,
                blade.map(|_| x.spin.cd),
                (self.hp.length() - x.elapsed) as f64 / 3e6,
                gcd,
                window,
                Some((x.thunder.clap, x.thunder.blast_left)),
            )? {
                Some(a) => a,
                None if self.h.slayer.is_none() => return Ok((None, self.idle(x, speed, window))),
                None => return Err(Error::Entry.into()),
            }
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

#[cfg(test)]
mod tests {
    use super::super::{tests::thane, Health, Rage, SlayerTiming};
    use super::*;

    #[test]
    fn attack_power_expiry_does_not_add_a_poll_or_spend_a_successor_draw() {
        use super::super::{Candidate, Horizon};
        use crate::fury::{equipped::ItemStats, profile::Control};
        let actor = Control::Elkardia
            .load_static(include_str!(concat!(
                env!("CARGO_MANIFEST_DIR"),
                "/../fury-poc/hero.simc"
            )))
            .unwrap();
        let c = actor.candidate();
        let mut items = c.items.to_vec();
        items.push(ItemStats {
            strength: 3.,
            ..Default::default()
        });
        let inputs = [
            Candidate {
                race: "pandaren",
                items: &items,
                ..c
            },
            Candidate { race: "orc", ..c },
        ];
        let mut models = Horizon::prepare_thane_variable_charge(&inputs, 1).unwrap();
        for m in &mut models {
            m.set_variable_timing(SlayerTiming::M70).unwrap();
        }
        let out = Horizon::compare(&models, 119_749_000, 681289, 32, 1)
            .unwrap()
            .0;
        let (a, b) = (out[0], out[1]);
        assert_eq!(a.decisions, b.decisions);
        assert_eq!(a.rampage_casts, b.rampage_casts);
        assert_eq!(a.work, b.work);
        assert!(a.dps < b.dps);
    }

    fn idle() -> Point {
        let mut x = Point {
            hands: [173 * MS, 3000 * MS],
            ..Point::default()
        };
        x.s.bt = 1000 * MS;
        x.s.debt = 60_000 * MS;
        x
    }

    #[test]
    fn avatar_expiry_alone_does_not_change_the_next_decision_time() {
        let h = thane(&[]);
        let v = h
            .variable
            .as_ref()
            .unwrap()
            .view(&h, Health::new(10_000_000).unwrap())
            .unwrap();
        let mut x = idle();
        x.s.storm.0 = (100 * MS) as u32;
        assert_eq!(v.idle(&x, v.law.speed(&x), 0), 173 * MS);
    }

    #[test]
    fn thane_waits_for_contact_and_only_a_landed_hit_enables_rampage() {
        let h = thane(&[]);
        let v = h
            .variable
            .as_ref()
            .unwrap()
            .view(&h, Health::new(10_000_000).unwrap())
            .unwrap();
        let mut x = idle();
        x.s.rage = Rage::from_points(v.model(&x).cost.points() - 1.).unwrap();
        let mut mass = [0.; 2];
        v.row(x, &mut None, |mut y, p, r| {
            assert_eq!(y.elapsed, 173 * MS);
            assert!(y.hands[0] > 0 && r.damage > 0.);
            assert_eq!(y.queued, None);
            let landed = y.s.rage > x.s.rage;
            mass[usize::from(landed)] += p;
            let (action, wait) = v.decide(&mut y, &mut Reward::default())?;
            assert_eq!(action, landed.then_some(Action::Rampage));
            if !landed {
                assert_eq!(wait, 827 * MS);
            }
            Ok(())
        })
        .unwrap();
        assert!((mass[0] - 0.19).abs() < 1e-10);
        assert!((mass[1] - 0.81).abs() < 1e-10);
    }

    #[test]
    fn execute_waits_for_health_even_if_its_cooldown_would_queue_earlier() {
        for extra in [&[][..], &[112279][..]] {
            let mut h = thane(extra);
            h.set_variable_timing(SlayerTiming {
                queue_ms: 250,
                ..Default::default()
            })
            .unwrap();
            let hp = Health::new(10_000_000).unwrap();
            let v = h.variable.as_ref().unwrap().view(&h, hp).unwrap();
            let mut x = idle();
            x.s.rage = Rage::from_points(40.).unwrap();
            x.elapsed = hp.execute_at(!extra.is_empty()) - 120 * MS;
            x.s.execute = 300 * MS;
            assert_eq!(
                v.decide(&mut x, &mut Reward::default()).unwrap(),
                (None, 120 * MS)
            );
            x.elapsed += 120 * MS;
            x.s.execute -= 120 * MS;
            assert_eq!(
                v.decide(&mut x, &mut Reward::default()).unwrap(),
                (None, 180 * MS)
            );
            assert_eq!(x.queued, Some(Action::Execute));
        }
    }

    #[test]
    fn idle_retries_cross_the_queue_window_without_advancing_the_hit() {
        let mut h = thane(&[]);
        for timing in [SlayerTiming::M70_FIXED, SlayerTiming::M70] {
            h.set_variable_timing(timing).unwrap();
            let v = h
                .variable
                .as_ref()
                .unwrap()
                .view(&h, Health::new(10_000_000).unwrap())
                .unwrap();
            let mut x = idle();
            x.hands = [2000 * MS; 2];
            x.s.bt = 423 * MS;
            let mut mass = 0.;
            let mut second = 0.;
            v.row(x, &mut None, |mut y, p, r| {
                assert_eq!(r.damage, 0.);
                assert_eq!(y.queued, None);
                assert!((173 * MS..373 * MS).contains(&y.elapsed));
                let (action, wait) = v.decide(&mut y, &mut Reward::default())?;
                assert_eq!(action, None);
                assert_eq!(y.queued, Some(Action::Bloodthirst));
                assert_eq!(y.elapsed + wait, 423 * MS);
                mass += p;
                second += p * (y.elapsed as f64 / MS as f64 - 200.).powi(2);
                Ok(())
            })
            .unwrap();
            assert!((mass - 1.).abs() < 1e-10);
            assert_eq!(second > 0., timing == SlayerTiming::M70);
        }
    }
}

#[cfg(test)]
mod cancellation;

#[cfg(test)]
mod charges;
