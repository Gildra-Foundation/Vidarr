//! Foreground rewards and the same strike outcomes at Unhinged contacts.
//! Do not sample damage rolls. Only split on state which can affect later
//! rewards, including a forced grant during the current Execute.
use super::*;
use impact::Cuts;

#[derive(Clone, Copy)]
struct Band {
    start: u64,
    end: u64,
    cuts: Cuts,
}
#[derive(Clone, Copy)]
struct Lane {
    x: Point,
    r: Reward,
    p: f64,
    index: usize,
    pair: bool,
}

type Emit<'a> = dyn FnMut(Point, f64, Reward) -> Result<(), Failure> + 'a;

fn hasted(ms: u64, speed: Speed) -> u64 {
    // Match the decision clock when a cooldown is an integral number of GCDs.
    ms * (1_500_000. * speed.attack_haste).round() as u64 / 500
}

impl Spin {
    fn add(&mut self, rules: super::super::spin::Rules, n: u8) {
        if n > 0 && rules.cap > 0 {
            self.target = (self.target + n).min(rules.cap);
            self.target_left = rules.lifetime;
        }
    }
}

impl View<'_> {
    pub(super) fn row(
        &self,
        mut x: Point,
        draw: &mut Option<Ticket>,
        mut emit: impl FnMut(Point, f64, Reward) -> Result<(), Failure>,
    ) -> Result<(), Failure> {
        let mut r = Reward {
            decisions: 1.,
            ..Default::default()
        };
        if x.cooldown == 0 && x.spin.remaining == 0 {
            let phase = self.phases(&x);
            if let Some(cast) = phase.cast() {
                phase.activate(&mut x.s)?;
                x.reck = 3000 * cast.duration_ms;
                x.cooldown = 3000 * cast.cooldown_ms;
                x.auras.manual(&self.law.auras)?;
                r.casts = 1.;
            }
        }
        let m = self.model(&x);
        let speed = self.law.speed(&x);
        let gcd = (1_500_000. * speed.attack_haste).round().max(750000.) as u64;
        let mut duration = 3 * gcd;
        let blade = self.terms(&x).blade.as_ref();
        let action = if x.spin.remaining > 0 {
            let bolt = blade.ok_or(Error::Entry)?.bolt.is_some();
            if bolt && x.spin.bolt == 0 {
                Some(Action::StormBolt)
            } else {
                duration = duration.min(x.spin.remaining);
                if bolt {
                    duration = duration.min(x.spin.bolt);
                }
                None
            }
        } else {
            let mut s = x.s;
            s.sd.stacks = x.sd.stacks();
            let ready = m.strikes.ready_debt;
            s.debt = if s.debt <= hasted(ready, speed) {
                0
            } else {
                ready + 1
            };
            Some(
                m.choose_timed(
                    s,
                    None,
                    blade.map(|_| x.spin.cd),
                    (self.hp.length() - x.elapsed) as f64 / 3e6,
                    gcd,
                )?
                .ok_or(Error::Entry)?,
            )
        };
        let (cuts, tail) = self.law.layout.split(x.tail, action, duration)?;
        x.tail = tail;
        let band = Band {
            cuts,
            start: x.elapsed,
            end: (x.elapsed + duration).min(self.hp.length()),
        };
        let death = match self.law.sd {
            Some(sd) => x.sd.attempts(sd, action, speed.attack_haste)?,
            None => [(x.sd, 1., false), (x.sd, 0., false)],
        };
        for ((sd, _, reset), p) in death.into_iter().zip(weights(death.map(|d| d.1), draw)) {
            if p == 0. {
                continue;
            }
            let mut l = Lane {
                x,
                r,
                p,
                index: 0,
                pair: action == Some(Action::Bladestorm),
            };
            l.x.sd = sd;
            if reset {
                l.x.s.execute = 0;
            }
            let attempts = match action {
                Some(Action::Bloodthirst | Action::Execute) => 1,
                Some(Action::RagingBlow | Action::CrushingBlow) => 2,
                _ => 0,
            };
            self.dominance(
                l,
                attempts,
                action == Some(Action::Execute),
                draw,
                |mut l, forced, draw| match action {
                    Some(
                        a @ (Action::Bloodthirst
                        | Action::Bloodbath
                        | Action::RagingBlow
                        | Action::CrushingBlow),
                    ) => self.strike(l, a, false, draw, |l, d| self.sweep(&band, l, d, &mut emit)),
                    Some(Action::Rampage) => {
                        let outcomes = m.rampage.outcomes();
                        let w = weights(outcomes.map(|o| o.probability), draw);
                        let mut base = l;
                        base.r.hit(
                            Direct::Rampage,
                            m.rampage.damage[0] * self.direct(&x) * x.auras.wrath(&self.law.auras),
                        );
                        #[cfg(feature = "slayer-audit")]
                        {
                            base.r.audit.rage += m.cost.points();
                        }
                        base.r.rampages = 1.;
                        base.x.s.enrage = 1000 * m.rampage.enrage_ms;
                        base.x.s.enrage_pad = 0;
                        base.x.auras.rampage(&self.law.auras)?;
                        self.anger(&mut base.x, m.cost)?;
                        self.apply(&mut base, Action::Rampage, false, speed)?;
                        let recharge = hasted(m.strikes.recharge, self.law.speed(&base.x));
                        for (o, q) in outcomes.into_iter().zip(w) {
                            if q == 0. {
                                continue;
                            }
                            let mut child = base;
                            child.p *= q;
                            child.x.gain(m, m.cost, Rage::from_points(o.refund)?)?;
                            let s = &mut child.x.s;
                            s.debt = s
                                .debt
                                .saturating_sub(u64::from(o.restored_charges) * recharge);
                            if o.hack_and_slash {
                                s.hack = 3000 * m.rampage.hack_buff_ms;
                            }
                            self.sweep(&band, child, draw, &mut emit)?;
                        }
                        Ok(())
                    }
                    _ => {
                        if let Some(a) = action {
                            self.other(&mut l, a, speed, reset || forced, band.end - band.start)?;
                        }
                        self.sweep(&band, l, draw, &mut emit)
                    }
                },
            )?;
        }
        Ok(())
    }

    fn direct(&self, x: &Point) -> f64 {
        self.model(x).physical * self.factor(x)
    }

    fn anger(&self, x: &mut Point, spend: Rage) -> Result<(), Failure> {
        if let Some(a) = self.phases(x).cast().and_then(|c| c.anger) {
            x.cooldown = x.cooldown.saturating_sub(3 * a.reduction_us(spend)?);
        }
        Ok(())
    }

    fn dominance(
        &self,
        mut lane: Lane,
        n: u8,
        execute: bool,
        draw: &mut Option<Ticket>,
        mut visit: impl FnMut(Lane, bool, &mut Option<Ticket>) -> Result<(), Failure>,
    ) -> Result<(), Failure> {
        if n == 0 {
            return visit(lane, false, draw);
        }
        let Lane { x, r, .. } = &mut lane;
        let up = x.s.enrage > 0;
        let t = self.terms(x);
        let strike = t.strike[usize::from(up)];
        let chance = if x.auras.ready() {
            strike.chance(x.auras.failures(), n)
        } else {
            0.
        };
        let scale = self.direct(x);
        r.slayer += chance * strike.damage * scale;
        r.slayer_hits += chance;
        if execute {
            r.executioner += t.execute.expected_bonus(up, x.auras.executioner(), chance) * scale;
        }
        for (i, p) in weights([1. - chance, chance], draw).into_iter().enumerate() {
            if p == 0. {
                continue;
            }
            let mut l = lane;
            l.p *= p;
            let grant = l.x.auras.strike(&self.law.auras, n, i == 1)?;
            if grant {
                l.x.sd.grant(self.law.sd.ok_or(Error::Entry)?);
                l.x.s.execute = 0;
                l.r.demise_grants += 1.;
            }
            visit(l, grant, draw)?;
        }
        Ok(())
    }

    fn strike(
        &self,
        mut lane: Lane,
        a: Action,
        background: bool,
        draw: &mut Option<Ticket>,
        mut visit: impl FnMut(Lane, &mut Option<Ticket>) -> Result<(), Failure>,
    ) -> Result<(), Failure> {
        let m = self.model(&lane.x);
        let t = &m.strikes;
        let speed = self.law.speed(&lane.x);
        let effects = m.effects(lane.x.s, Some(a), None)?;
        let damage = self.direct(&lane.x)
            * effects
                .iter()
                .map(|e| e.probability * e.damage)
                .sum::<f64>();
        if background {
            lane.r.unhinged += damage;
        } else {
            lane.r.hit(
                if matches!(a, Action::Bloodthirst | Action::Bloodbath) {
                    Direct::Blood
                } else {
                    Direct::Blow
                },
                damage,
            );
        }
        for (e, q) in effects
            .into_iter()
            .zip(weights(effects.map(|e| e.probability), draw))
        {
            if q == 0. {
                continue;
            }
            let mut l = lane;
            l.p *= q;
            let Lane { x, r, .. } = &mut l;
            if matches!(a, Action::Bloodthirst | Action::Bloodbath) {
                let mut gain = m.bt_gain;
                if let Some(c) = m.cold.filter(|_| e.blood_crit && x.cold == 0) {
                    x.cold = 3000 * c.icd_ms;
                    gain = Rage::from_points(gain.points() + c.rage.points())?;
                }
                if background {
                    r.unhinged_bt += f64::from(a == Action::Bloodthirst);
                    r.unhinged_bb += f64::from(a == Action::Bloodbath);
                    r.unhinged_crits += f64::from(e.blood_crit);
                    r.unhinged_rage += gain.points();
                } else {
                    x.s.bt = hasted(3 * t.gcd_ms, speed);
                }
                x.s.fresh_meat = false;
                x.gain(m, Rage::default(), gain)?;
                x.s.enrage = e.enrage;
                x.s.enrage_pad = e.enrage_pad;
            } else {
                x.s.hack = 0;
                x.s.opportunist = if e.reset_blow && x.s.opportunist == 0 {
                    t.opportunist_thirds
                } else {
                    0
                };
                if e.reset_blow {
                    self.law.speed.grant(&mut x.speed, Trigger::BlowReset)?;
                } else {
                    x.s.debt += hasted(t.recharge, speed);
                }
                x.gain(m, Rage::default(), m.rb_gain)?;
            }
            self.apply(&mut l, a, e.blood_crit, speed)?;
            visit(l, draw)?;
        }
        Ok(())
    }

    fn apply(&self, l: &mut Lane, a: Action, crit: bool, speed: Speed) -> Result<(), Failure> {
        let x = &mut l.x;
        x.s.blood = self
            .model(x)
            .blood
            .advance_fixed(x.s.blood, Some(a), crit, 0, self.h.unit)?;
        x.dots.apply(
            self.slayer,
            self.phases(x),
            a,
            crit,
            speed.attack_haste,
            &mut l.r,
        )?;
        self.law.rescale(x, speed)
    }

    fn other(
        &self,
        l: &mut Lane,
        a: Action,
        speed: Speed,
        reset: bool,
        length: u64,
    ) -> Result<(), Failure> {
        let Lane { x, r, .. } = l;
        let up = usize::from(x.s.enrage > 0);
        let m = self.model(x);
        let t = self.terms(x);
        let scale = self.direct(x);
        match a {
            Action::Execute => {
                let e = m.execute.ok_or(Error::Entry)?[up];
                let spend = e.cost(x.s.rage).ok_or(Error::Stats)?;
                x.gain(m, spend, e.rage)?;
                self.anger(x, spend)?;
                r.executes = 1.;
                r.hit(Direct::Execute, e.expected_damage() * scale);
                #[cfg(feature = "slayer-audit")]
                {
                    r.audit.rage += spend.points();
                }
                if !reset {
                    x.s.execute = hasted(e.base_cooldown_ms, speed);
                }
                if x.sd.consume() {
                    let k = x.auras.executioner();
                    let rules = self.slayer.rules;
                    r.reap += self.slayer.reap(x.auras.berserk(), x.reck > 0, up != 0) * scale;
                    x.spin
                        .add(rules, k * rules.grants + t.reap.map_or(0, |t| t[0].add));
                    let saved = x.spin.cd.min(rules.reduction * u64::from(k));
                    r.blade_cdr_seconds += saved as f64 / 3e6;
                    x.spin.cd -= saved;
                    if let Some(b) = &t.blade {
                        x.spin.demise = (x.spin.demise + 1).min(b.hit[0].demise_cap);
                        x.spin.demise_left = 3000 * b.hit[0].demise_duration_ms;
                    }
                }
                x.auras.execute(&self.law.auras);
            }
            Action::Whirlwind => {
                x.gain(m, Rage::default(), m.whirlwind[0].rage)?;
                r.hit(
                    Direct::Whirlwind,
                    m.whirlwind[up].damage[..2].iter().sum::<f64>() * scale,
                );
            }
            Action::OdynsFury => {
                let spell = m.odyn.ok_or(Error::Entry)?.spell;
                x.gain(m, Rage::default(), spell.rage)?;
                x.s.odyn = (3000 * spell.cooldown_ms) as u32;
                x.s.enrage = m.strikes.duration_us;
                x.s.enrage_pad = 0;
                r.odyn += spell.hits.iter().sum::<f64>() * scale;
                r.odyn_casts = 1.;
                #[cfg(feature = "slayer-audit")]
                {
                    let [a, b, c, d] = spell.hits;
                    r.audit.odyn_mh += (a + c) * scale;
                    r.audit.odyn_oh += (b + d) * scale;
                }
            }
            Action::Bladestorm => {
                let hit = t.blade.as_ref().ok_or(Error::Entry)?.hit[0];
                x.spin.cd = 3000 * hit.cooldown_ms;
                x.spin.remaining = 3 * hit
                    .schedule_at(x.spin.demise, speed.attack_haste)?
                    .duration_us;
                x.spin.tick = 0;
                x.spin.odd = false;
                r.bladestorm_casts = 1.;
                r.demise_stacks_spent = f64::from(x.spin.demise);
            }
            Action::StormBolt => {
                let bolt = t.blade.as_ref().and_then(|b| b.bolt).ok_or(Error::Entry)?[up];
                x.spin.bolt = 3000 * bolt.cooldown_ms;
                r.bolt_casts = 1.;
                if length >= 3 * bolt.travel_us {
                    r.bolt = bolt.with_overwhelmed(x.spin.target)? * m.physical;
                }
            }
            _ => return Err(Error::Entry.into()),
        }
        self.apply(l, a, false, speed)
    }
}

mod interval;
