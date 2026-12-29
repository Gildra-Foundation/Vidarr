//! Integrate a bounded action interval over constant stat segments. Only
//! a white-hit group, the last Rampage hand or Unhinged can add branches.
//! Periodic effects are contracted by their clocks, not by rolling ticks.
use super::*;
use impact::Impact;

impl View<'_> {
    pub(super) fn sweep(
        &self,
        b: &Band,
        lane: &mut Lane,
        draw: &mut Option<Ticket>,
        emit: &mut Emit<'_>,
    ) -> Result<(), Failure> {
        'segment: loop {
            let (x, r) = (&mut lane.x, &mut lane.r);
            // A simultaneous white swing closes the preceding interval.
            // Retain a pending final pair through every exact successor,
            // even after its remaining duration has reached zero.
            if x.hands.contains(&0) {
                let speed = self.law.speed(x);
                let m = self.model(x);
                let idx = match x.hands {
                    [0, 0] => 2,
                    [0, _] => 0,
                    _ => 1,
                };
                let white = self.law.white(x, idx);
                #[cfg(feature = "slayer-audit")]
                {
                    r.audit.swings += if idx == 2 { 2. } else { 1. };
                }
                r.hit(
                    Direct::White,
                    white.damage
                        * speed.swing_damage
                        * m.physical
                        * if m.avatar { self.law.avatar_white } else { 1. },
                );
                for (e, q, late) in self.law.contacts(x, idx, draw) {
                    if q == 0. {
                        continue;
                    }
                    let mut scratch = None;
                    let l = lane.child(q, draw, &mut scratch);
                    l.r.gain(&mut l.x, m, Rage::default(), e.rage)?;
                    self.law.contact(&mut l.x, speed, e.trigger, late)?;
                    // A unit edge is the sole successor. Continue in
                    // place without retaining the parent on the stack.
                    if draw.is_some() {
                        continue 'segment;
                    }
                    self.sweep(b, l, draw, emit)?;
                }
                return Ok(());
            }
            if lane.pair {
                lane.pair = false;
                let t = self.terms(x)?.blade.as_ref().ok_or(Error::Entry)?;
                let speed = self.law.speed(x);
                // Schedule the next period before Unhinged changes Enrage.
                let gap = 3 * t.hit[0]
                    .schedule_at(x.spin.demise, speed.attack_haste)?
                    .period_us;
                if self.slayer.ok_or(Error::Entry)?.unhinged && x.spin.odd {
                    let a = if self.model(x).replaced {
                        Action::Bloodbath
                    } else {
                        Action::Bloodthirst
                    };
                    return self.dominance(
                        lane,
                        u8::from(a == Action::Bloodthirst),
                        false,
                        draw,
                        |l, _, d| {
                            self.strike(l, a, true, d, |l, d| {
                                self.pair(l, gap)?;
                                self.sweep(b, l, d, emit)
                            })
                        },
                    );
                }
                self.pair(lane, gap)?;
                continue;
            }
            let cut = b.cuts.get(lane.index);
            if let Some((_, impact)) = cut.filter(|(at, _)| *at == x.elapsed - b.start) {
                lane.index += 1;
                let m = self.model(x);
                let scale = self.direct(x);
                match impact {
                    Impact::Whirl(i) => {
                        let hits = &m.whirlwind[usize::from(x.s.enrage > 0)].damage;
                        r.hit(Direct::Whirlwind, scale * (hits[i] + hits[i + 1]));
                    }
                    Impact::Second => r.rampage_hit(
                        x,
                        scale * x.auras.wrath(&self.law.auras) * m.rampage.damage[1],
                    ),
                    Impact::Tail | Impact::Last => {
                        r.rampage_hit(
                            x,
                            scale
                                * x.auras.wrath(&self.law.auras)
                                * m.rampage.damage[2..].iter().sum::<f64>(),
                        );
                        // The fourth hand consumes the buff after its own hit,
                        // even when a faster GCD left the pair in the next row.
                        x.brutal = 0;
                        let speed = self.law.speed(x);
                        if self.law.speed.frenzy_max > 0 {
                            // At least one GCD separates consecutive fourth hits.
                            x.frenzy_pending = u64::from(self.law.timing.frenzy_ms) * 3000;
                            if x.frenzy_pending == 0 {
                                self.law
                                    .speed
                                    .grant(&mut x.speed, Trigger::FourthRampageHit)?;
                                self.law.rescale(x, speed)?;
                            }
                        }
                        return self
                            .dominance(lane, 1, false, draw, |l, _, d| self.sweep(b, l, d, emit));
                    }
                }
                continue;
            }
            // A haste change can move a queued cooldown earlier. If it
            // moves later, the next row continues waiting for the same spell.
            let wait = self.pending_delay(x);
            if x.elapsed == b.end || wait == 0 {
                if wait == 0 && x.elapsed < b.end {
                    // A queued wait has no new foreground hit. Its incoming
                    // Rampage pair advances only by the actual elapsed time.
                    x.tail = b.incoming.saturating_sub(x.elapsed - b.start);
                }
                // Cyclone and Rend are passive outputs shared by multiple
                // builds. Reward::passives adds those exactly once later.
                let rest = |unhinged| {
                    r.slayer
                        + r.lightning
                        + r.clap
                        + r.blast
                        + r.executioner
                        + unhinged
                        + r.bladestorm
                        + r.bolt
                        + r.reap
                        + r.gushing
                        + r.odyn
                        + r.wounds
                        + r.bath
                };
                r.damage += rest(r.unhinged);
                if self.alternative.is_some() {
                    r.alternative.damage += rest(r.alternative.unhinged);
                }
                if x.elapsed == self.hp.length() {
                    // Empty pull. Effective gains = spending plus terminal balance.
                    #[cfg(feature = "slayer-audit")]
                    {
                        r.audit.rage += x.s.rage.points();
                        r.audit.final_rage = x.s.rage.points();
                    }
                    r.final_damage = r.damage;
                    r.final_lightning = r.lightning;
                    r.alternative.final_damage = r.alternative.damage;
                    r.final_blade = r.bladestorm;
                    r.final_brutal = r.brutal;
                    r.final_rend = r.rend;
                }
                return emit(lane);
            }
            let mut dt = (b.end - x.elapsed)
                .min(wait)
                .min(x.hands[0])
                .min(x.hands[1]);
            if let Some((t, _)) = cut {
                dt = dt.min(b.start + t - x.elapsed);
            }
            if x.spin.remaining > 0 {
                dt = dt.min(x.spin.tick);
            }
            let (left, bonus) = self.borne(x);
            let change = [
                x.auras.next_change().unwrap_or(0),
                x.racial.live(self.law.racial),
                x.speed.next_change().unwrap_or(0),
                x.frenzy_pending,
                x.s.enrage_thirds(),
                x.reck,
                u64::from(x.s.storm.0),
                x.spin.target_left,
                left,
            ]
            .into_iter()
            .filter(|&t| t != 0)
            .min()
            .unwrap_or(u64::MAX);
            dt = dt.min(change);
            // On a tie with a pair, periodic rewards see the new target
            // stacks but the Unhinged strike itself still reads the old ones.
            let boundary = dt == change || (x.spin.remaining > 0 && x.spin.tick == dt);
            let equality = boundary && x.dots.next_tick().is_some_and(|t| t <= dt);
            if dt == 0 {
                return Err(Error::Stats.into());
            }
            lane.pair = x.spin.remaining > 0 && x.spin.tick == dt;
            let speed = self.law.speed(x);
            self.periodic(
                x,
                r,
                speed,
                if left > 0 { 1. + bonus } else { 1. },
                dt - u64::from(equality),
                false,
            )?;
            self.advance(x, r, speed, dt)?;
            if equality {
                let (left, bonus) = self.borne(x);
                self.periodic(
                    x,
                    r,
                    self.law.speed(x),
                    if left > 0 { 1. + bonus } else { 1. },
                    1,
                    lane.pair,
                )?;
            }
        }
    }

    fn pair(&self, l: &mut Lane, gap: u64) -> Result<(), Failure> {
        let Lane { x, r, .. } = l;
        let hit =
            self.terms(x)?.blade.as_ref().ok_or(Error::Entry)?.hit[usize::from(x.s.enrage > 0)];
        let m = self.model(x);
        let rules = self.slayer.ok_or(Error::Entry)?.rules;
        let first = hit.damage[0] * self.factor(x);
        x.spin.add(rules, hit.overwhelmed_after);
        let second = hit.damage[1] * self.factor(x)
            / (1. + rules.per_stack * f64::from(hit.overwhelmed_after));
        r.bladestorm += (first + second) * m.physical;
        r.bladestorm_ticks += 1.;
        r.bladestorm_rage += hit.rage.points();
        r.gain(x, m, Rage::default(), hit.rage)?;
        if x.spin.remaining == 0 {
            x.spin.demise = 0;
            x.spin.demise_left = 0;
            x.brutal = self.brutal_window;
            x.spin.odd = false;
            let old = self.law.speed(x);
            self.law.speed.grant(&mut x.speed, Trigger::BladestormEnd)?;
            self.law.rescale(x, old)?;
        } else {
            x.spin.tick = x.spin.remaining.min(gap);
            x.spin.odd = !x.spin.odd;
        }
        Ok(())
    }

    fn borne(&self, x: &Point) -> (u64, f64) {
        self.model(x)
            .blood
            .periodic_thirds(x.s.blood, false, self.h.unit, 1500)
    }

    fn periodic(
        &self,
        x: &mut Point,
        r: &mut Reward,
        speed: Speed,
        borne: f64,
        dt: u64,
        pair: bool,
    ) -> Result<(), Failure> {
        let factor = if pair {
            let hit = self.terms(x)?.blade.as_ref().ok_or(Error::Entry)?.hit[0];
            let rules = self.slayer.ok_or(Error::Entry)?.rules;
            1. + rules.per_stack * f64::from((x.spin.target + hit.overwhelmed_after).min(rules.cap))
        } else {
            self.factor(x)
        };
        x.dots.advance(
            self.slayer_at(x),
            self.model(x),
            x.auras.berserk(),
            x.reck > 0,
            x.s.enrage > 0,
            borne,
            factor,
            speed.attack_haste,
            dt,
            r,
        )
    }

    fn advance(&self, x: &mut Point, r: &mut Reward, speed: Speed, dt: u64) -> Result<(), Failure> {
        #[cfg(feature = "slayer-audit")]
        {
            if x.speed.active(Active::default()).wild_strikes {
                r.audit.wild += dt as f64 / 3e6;
            }
            if x.auras.berserk() > 0 {
                r.audit.berserk += dt as f64 / 3e6;
            }
        }
        r.reck_time += dt.min(x.reck) as f64 / 3e6;
        r.racial_time += dt.min(x.racial.live(self.law.racial)) as f64 / 3e6;
        r.locked_seconds += dt.min(x.spin.remaining) as f64 / 3e6;
        r.overwhelmed_seconds += dt.min(x.spin.target_left) as f64 / 3e6;
        x.s.blood = self
            .model(x)
            .blood
            .advance_fixed(x.s.blood, None, false, dt, self.h.unit)?;
        x.elapsed += dt;
        x.racial.advance(dt);
        for t in [
            &mut x.reck,
            &mut x.cooldown,
            &mut x.cold,
            &mut x.s.bt,
            &mut x.s.execute,
            &mut x.s.debt,
            &mut x.spin.cd,
            &mut x.spin.bolt,
            &mut x.spin.remaining,
            &mut x.spin.tick,
            &mut x.spin.target_left,
            &mut x.spin.demise_left,
        ] {
            *t = t.saturating_sub(dt);
        }
        if x.s.storm.0 > 0 {
            r.avatar_time += dt as f64 / 3e6;
        }
        self.law.thunder.advance(x, dt);
        if x.power_left > 0 {
            x.power_left = x.power_left.saturating_sub(dt as u32);
            if x.power_left == 0 {
                x.s.power = Default::default();
            }
        }
        x.s.hack = x.s.hack.saturating_sub(dt as u32);
        x.brutal = x.brutal.saturating_sub(dt as u32);
        x.fierce = x.fierce.saturating_sub(dt as u32);
        x.s.opportunist = x.s.opportunist.saturating_sub(dt as u32);
        x.s.odyn = x.s.odyn.saturating_sub(dt as u32);
        let enrage = x.s.enrage_thirds().saturating_sub(dt);
        x.s.enrage = enrage.div_ceil(3);
        x.s.enrage_pad = (3 * x.s.enrage - enrage) as u8;
        if x.spin.target_left == 0 {
            x.spin.target = 0;
        }
        if x.spin.demise_left == 0 {
            x.spin.demise = 0;
        }
        for hand in &mut x.hands {
            *hand -= dt;
        }
        x.sd.advance(dt);
        x.auras.advance(&self.law.auras, dt)?;
        x.speed.advance(dt);
        let mut speed = speed;
        if x.frenzy_pending > 0 {
            x.frenzy_pending -= dt;
            if x.frenzy_pending == 0 {
                // Older expirations precede the delayed fourth-hit grant.
                // M70 buff.cpp:2741,2982 adjusts running clocks on each
                // change, even if the second restores the original rate.
                if self.law.timing.whole_ms {
                    self.law.rescale(x, speed)?;
                    speed = self.law.speed(x);
                }
                self.law
                    .speed
                    .grant(&mut x.speed, Trigger::FourthRampageHit)?;
            }
        }
        self.law.rescale(x, speed)
    }
}

#[cfg(test)]
mod overlap;
