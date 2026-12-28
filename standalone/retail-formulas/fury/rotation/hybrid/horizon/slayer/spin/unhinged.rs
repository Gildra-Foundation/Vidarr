//! Unhinged (M70 sc_warrior.cpp:3245–3351). Split one locked row
//! only at odd ticks, before the two hands. The instant tick is zero.
//! At most two contacts per row. Exact and sampled contractions share
//! all conditional rewards and destinations.
use super::super::super::{executioner::Contacts, Clock, Horizon, Ticket};
use super::{Action, Cursor, Error, Failure, Frame, Rage, Reward, Slayer, Split, Window};
use crate::fury::{
    rotation::{storm::Phases, Effect, Model},
    sudden_death::Branch,
    weapon_window::Schedule,
};

// Refine one uniform coordinate without drawing per effect. Exact mode
// simply retains the original probabilities, including zero-mass edges.
fn weights<const N: usize>(p: [f64; N], draw: &mut Option<Ticket>) -> [f64; N] {
    let Some(ticket) = draw else { return p };
    let mut left = 1.;
    let mut result = [0.; N];
    let last = p.iter().rposition(|&q| q > 0.).expect("nonempty law");
    for (i, q) in p.into_iter().enumerate() {
        if q == 0. {
            continue;
        }
        if i == last || q >= left || ticket.pick(q / left) == 0 {
            result[i] = 1.;
            ticket.0 = ticket.0.min(1.0_f64.next_down());
            return result;
        }
        left -= q;
    }
    unreachable!()
}

#[derive(Clone, Copy)]
struct Node {
    c: Cursor,
    contacts: Contacts,
    forced: Option<u64>,
    mass: f64,
}

struct Lock<'a> {
    horizon: &'a Horizon,
    clock: Clock,
    law: &'a Slayer,
    phases: &'a Phases,
    frame: Option<Frame<'a>>,
    hands: Schedule,
    w: Window,
    length: u64,
    terminal: bool,
    split: Split,
}

impl Horizon {
    pub(in crate::fury::rotation::hybrid::horizon) fn has_contacts(
        &self,
        c: &Cursor,
        split: Split,
    ) -> bool {
        (c.spin.active() || split.action == Some(Action::Bladestorm))
            && self.slayer.as_ref().is_some_and(|law| law.unhinged)
    }

    pub(in crate::fury::rotation::hybrid::horizon) fn contacts(
        &self,
        mut c: Cursor,
        clock: Clock,
        first: bool,
        split: Split,
        draw: Option<f64>,
        mut emit: impl FnMut(Cursor, f64),
    ) -> Result<(Reward, bool), Failure> {
        let law = self.slayer.as_ref().ok_or(Error::Entry)?;
        let remaining = clock.health.length() - c.elapsed;
        let w = law.window(&c, split, remaining)?;
        let duration = (split.degrees * self.unit).max(w.terminal);
        let length = remaining.min(duration);
        let terminal = remaining <= duration;
        let table = &self.phases[self.map[clock.health.index(c.elapsed)]];
        let phases = &table.phases;
        let model = phases.during(c.s, c.reck).0;
        let frame = table
            .stacks
            .as_ref()
            .map(|t| t.frame(phases, c.mark, first, split.action))
            .transpose()?;
        if let Some(f) = frame {
            c.mark = f.window.next(split.degrees);
        }
        let frame = frame.filter(|f| f.active());
        let mut r = Reward {
            decisions: 1.,
            casts: f64::from(first),
            reck_time: c.reck.min(length) as f64 / 3e6,
            ..Default::default()
        };
        law.hits(&c, split, &w, frame, model.physical, length, &mut r)?;
        w.observe(&mut r, 0.);
        r.damage = r.bolt;
        // No spender during the lock. Adding the guaranteed tick rage at
        // once and capping after each further grant gives the same balance.
        c.s.rage = balance(model, c.s.rage, w.hold.ok_or(Error::Entry)?.1)?;
        let node = Node {
            contacts: c
                .tracker
                .contacts(law.unit, law.rampage_us, law.duration_us),
            c,
            forced: None,
            mass: 1.,
        };
        let row = Lock {
            horizon: self,
            clock,
            law,
            phases,
            frame,
            hands: clock.schedule.ok_or(Error::Stats)?,
            w,
            length,
            terminal,
            split,
        };
        row.segment(node, None, &mut draw.map(Ticket), &mut r, &mut emit)?;
        if terminal {
            r.final_damage = r.damage;
            r.final_rend = r.rend;
            r.final_blade = r.bladestorm;
        }
        Ok((r, terminal))
    }
}

fn balance(model: &Model, current: Rage, gain: Rage) -> Result<Rage, Failure> {
    Ok(model
        .rage
        .balance(current, Rage::default(), gain)?
        .ok_or(Error::Stats)?
        .remaining)
}

impl Lock<'_> {
    fn segment(
        &self,
        node: Node,
        contact: Option<usize>,
        draw: &mut Option<Ticket>,
        total: &mut Reward,
        emit: &mut impl FnMut(Cursor, f64),
    ) -> Result<(), Failure> {
        let ticks = &self.w.ticks[..self.w.n];
        let hit = contact.map(|i| ticks[i]);
        let start = hit.map_or(0, |t| t.at);
        let next = (contact.map_or(0, |i| i + 1)..ticks.len()).find(|&i| ticks[i].odd);
        let end = next.map_or(self.length, |i| ticks[i].at);
        let dt = end - start;
        let c = node.c;
        let left = c.reck.saturating_sub(start);
        let frame = self.frame.map(|f| f.shifted(start));
        // Vicious Contempt is strictly below 35% on the contact, which
        // can be in a different health phase from the start of this lock.
        let hp = self.clock.health.index(c.elapsed + start);
        let table = &self.horizon.phases[self.horizon.map[hp]];
        let phases = match frame {
            Some(f) => table
                .stacks
                .as_ref()
                .ok_or(Error::Entry)?
                .level(&table.phases, f.window.count(0)),
            None => &table.phases,
        };
        let model = phases.during(c.s, left).0;
        let action = hit.map(|_| {
            if model.replaced {
                Action::Bloodbath
            } else {
                Action::Bloodthirst
            }
        });
        let effects = model.effects(c.s, action, None)?;
        let terms = |t| {
            let k = self.frame.map_or(0, |f| f.window.count(t));
            &self.law.levels[2 * usize::from(k) + usize::from(c.reck > t)]
        };
        let strike = &terms(start).strike[usize::from(c.s.enrage > 0)];
        let check = action == Some(Action::Bloodthirst) && node.contacts.ready();
        let chance = if check {
            strike.chance(node.contacts.failures(), 1)
        } else {
            0.
        };
        if let Some(tick) = hit {
            // Both direct hits snapshot the prior Enrage. Integrate their
            // damage even when only one successor will be retained.
            let scale = model.physical * self.w.factor(tick.before);
            let direct = scale
                * effects
                    .iter()
                    .map(|e| e.probability * e.damage)
                    .sum::<f64>();
            let slayer = scale * chance * strike.damage;
            total.unhinged += node.mass * direct;
            total.slayer += node.mass * slayer;
            total.damage += node.mass * (direct + slayer);
            total.slayer_hits += node.mass * chance;
            let mut success = node.contacts;
            if chance > 0. && self.law.demise && success.strike(true, strike.icd_ms, true) {
                total.demise_grants += node.mass * chance;
            }
            total.unhinged_bt += node.mass * f64::from(!model.replaced);
            total.unhinged_bb += node.mass * f64::from(model.replaced);
        }
        let law = weights(effects.map(|e| e.probability), draw);
        for (e, p) in effects.into_iter().zip(law) {
            if p == 0. {
                continue;
            }
            let mut child = node;
            child.mass *= p;
            let mut reward = Reward::default();
            self.periodic(&mut child.c, model, action, e, start, dt, &mut reward)?;
            for tick in ticks
                .iter()
                .filter(|t| t.at >= start && (t.at < end || (next.is_none() && t.at == end)))
            {
                let cast = terms(tick.at).blade.as_ref().ok_or(Error::Entry)?;
                reward.bladestorm +=
                    model.physical * self.w.pair(tick, cast, e.enrage_thirds() > tick.at - start);
            }
            let (autos, swings) =
                self.hands
                    .after(c.elapsed + start)
                    .terms(dt, e.enrage_thirds(), |t| {
                        let at = frame.map_or(self.phases, |f| f.level(t));
                        &at.during(c.s, left.saturating_sub(t)).0.autos
                    })?;
            reward.damage = autos * model.physical
                + reward.bladestorm
                + reward.odyn
                + reward.bath
                + reward.wounds
                + reward.gushing;
            total.add(reward, child.mass);
            if self.terminal && next.is_none() {
                continue;
            }
            let outcomes = weights([1. - chance, chance], draw);
            for (i, q) in outcomes.into_iter().enumerate() {
                if q == 0. {
                    continue;
                }
                let mut branch = child;
                branch.mass *= q;
                if check
                    && branch
                        .contacts
                        .strike(i != 0, strike.icd_ms, self.law.demise)
                {
                    branch.forced = Some(start);
                }
                branch.contacts.advance(dt);
                let white = weights(swings.map(|s| s.1), draw);
                for ((gain, _), r) in swings.into_iter().zip(white) {
                    if r == 0. {
                        continue;
                    }
                    let mut edge = branch;
                    edge.mass *= r;
                    edge.c.s.rage = balance(model, edge.c.s.rage, gain)?;
                    if next.is_some() {
                        self.segment(edge, next, draw, total, emit)?;
                    } else {
                        self.finish(edge, draw, emit)?;
                    }
                }
            }
        }
        Ok(())
    }

    fn periodic(
        &self,
        c: &mut Cursor,
        model: &Model,
        action: Option<Action>,
        e: Effect,
        start: u64,
        dt: u64,
        reward: &mut Reward,
    ) -> Result<(), Failure> {
        let s = c.s;
        let mut effects = [Effect::default(); 4];
        effects[0] = Effect {
            probability: 1.,
            ..e
        };
        let frame = self.frame.map(|f| f.shifted(start));
        let left = c.reck.saturating_sub(start);
        let factor = |t| self.w.periodic(t + start, 0.);
        let refreshed = self.law.bleeds(
            model,
            s,
            action,
            &effects,
            frame,
            left,
            dt,
            &mut c.bleeds,
            reward,
            factor,
        );
        if e.blood_crit && model.cold.is_some() {
            c.bleeds[1] = refreshed;
        }
        let mut path = c.pending.path();
        path.observe_through_with_overwhelmed(
            model,
            s,
            action,
            dt,
            &effects,
            self.phases.wounds.as_ref(),
            left,
            frame,
            factor,
        )?;
        [reward.wounds, reward.bath] = path.damage();
        c.pending = path.pending();
        if let Some(cast) = model.odyn {
            let (clock, amount) = cast.reward_with_overwhelmed(
                model,
                s,
                action,
                &effects,
                self.phases.odyn.as_ref().ok_or(Error::Entry)?,
                frame,
                left,
                dt,
                factor,
            )?;
            c.s.odyn = clock;
            reward.odyn = amount[0];
        }
        if action.is_some() {
            c.s.fresh_meat = false;
            reward.unhinged_crits = f64::from(e.blood_crit);
            let mut gain = model.bt_gain.units();
            if let Some(cold) = model.cold.filter(|_| e.blood_crit && c.cold == 0) {
                gain += cold.rage.units();
                c.cold = (cold.icd_ms * 3000)
                    .try_into()
                    .map_err(|_| Error::Overflow)?;
            }
            let gain = Rage::from_units(gain);
            reward.unhinged_rage = gain.points();
            c.s.rage = balance(model, s.rage, gain)?;
        }
        c.cold = u64::from(c.cold).saturating_sub(dt) as u32;
        c.s.blood =
            model
                .blood
                .background(s.blood, action.is_some(), e.blood_crit, dt, self.law.unit)?;
        (c.s.enrage, c.s.enrage_pad) = e.enrage_after(dt);
        Ok(())
    }

    fn finish(
        &self,
        node: Node,
        draw: &mut Option<Ticket>,
        emit: &mut impl FnMut(Cursor, f64),
    ) -> Result<(), Failure> {
        let mut c = node.c;
        let ms = self.split.degrees * 500;
        let model = self.phases.during(c.s, c.reck).0;
        let degree = u64::from(c.spin.degree);
        c.spin = self.w.next;
        c.tracker = node.contacts.finish()?;
        c.cooldown = c.cooldown.saturating_sub(self.length);
        c.reck = c.reck.saturating_sub(self.length);
        c.elapsed += self.length;
        c.s.bt = c.s.bt.saturating_sub(ms);
        c.s.debt = c.s.debt.saturating_sub(ms);
        c.s.hack = c.s.hack.saturating_sub(model.elapsed(ms));
        c.s.opportunist = u64::from(c.s.opportunist).saturating_sub(self.length) as u32;
        if let Some(w) = model.executioners_wrath {
            c.s.wrath_age = w.advance(c.s.wrath_age, false, ms, |ms| model.elapsed(ms))?;
        }
        // Only the foreground has a natural RPPM check. Imminent Demise
        // adds an independent grant at the actual background contact.
        let death = match model.sd {
            Some(sd) => sd.row(c.s.sd, self.split.action, ms)?,
            None => [
                Branch {
                    probability: 1.,
                    ..Default::default()
                },
                Branch::default(),
            ],
        };
        let law = weights(death.map(|b| b.probability), draw);
        for (b, p) in death.into_iter().zip(law) {
            if p == 0. {
                continue;
            }
            let mut edge = c;
            edge.s.execute = if b.proc || node.forced.is_some() {
                0
            } else {
                c.s.execute.saturating_sub(ms)
            };
            edge.s.sd = if let Some(at) = node.forced {
                model.sd.ok_or(Error::Entry)?.background_grant(
                    c.s.sd,
                    b,
                    degree,
                    self.split.degrees,
                    at,
                )?
            } else {
                b.next
            };
            emit(edge, node.mass * p);
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::super::super::super::BleedClock;
    use super::super::super::tests::{build, model};
    use super::super::Spin;
    use super::*;

    fn close(a: f64, b: f64) {
        assert!((a - b).abs() <= 1e-9 * b.abs().max(1.), "{a} vs {b}");
    }

    #[test]
    fn opening_pair_is_plain_and_only_the_odd_tick_sees_fresh_meat() {
        let m = model(&build(&[112284, 136074, 117407]));
        let law = m.slayer.as_ref().unwrap();
        let cast = law.cast().unwrap();
        let t = cast.hit[0].schedule(0).unwrap().period_us;
        let mut c = m.initial(Rage::default());
        c.s.fresh_meat = true;
        let split = law.locked(&c, true).unwrap()[0];
        let at = |us| {
            m.contacts(c, m.clock(us).unwrap(), false, split, None, |_, _| panic!())
                .unwrap()
                .0
        };
        let pre = at(t - 1);
        let post = at(t);
        assert_eq!(
            (pre.bladestorm_ticks, pre.unhinged_bt, pre.slayer_hits),
            (1., 0., 0.)
        );
        assert_eq!(
            (post.bladestorm_ticks, post.unhinged_bt, post.unhinged_bb),
            (2., 1., 0.)
        );
        assert!(post.unhinged > 0. && post.slayer_hits > 0.);
        let w = law.window(&c, split, 3 * t).unwrap();
        let pair = w.pair(&w.ticks[1], cast, true) * m.phases[0].phases.during(c.s, 0).0.physical;
        close(post.bladestorm - pre.bladestorm, pair);
        close(post.damage - pre.damage, pair + post.unhinged + post.slayer);
        assert_eq!(post.final_damage, post.damage);
    }

    #[test]
    fn last_crit_blocks_only_bonus_rage_and_preserves_foreground_cooldown() {
        let m = model(&build(&[
            112284, 136074, 112271, 112270, 112281, 119139, 117417,
        ]));
        let law = m.slayer.as_ref().unwrap();
        let mut c = m.initial(Rage::default());
        c.reck = 12_000_000;
        c.cooldown = 30_000_000;
        c.spin = Spin {
            odd: true,
            degree: 6,
            end: 2 * m.unit,
            next_tick: 2 * m.unit,
            cooldown: 90_000_000,
            ..Default::default()
        };
        c.s.debt = m.phases[0].phases.up.strikes.ready_debt + 3000;
        c.s.bt = 1000;
        let split = law.locked(&c, false).unwrap()[0];
        let clock = m.clock(10_000_000).unwrap();
        let mut edges = Vec::new();
        let (r, _) = m
            .contacts(c, clock, false, split, None, |dest, p| {
                edges.push((dest, p))
            })
            .unwrap();
        let model = m.phases[0].phases.during(c.s, c.reck).0;
        let cold = model.cold.unwrap();
        close(r.unhinged_bb, 1.);
        close(
            r.unhinged_rage,
            model.bt_gain.points() + model.strikes.bt_crit * cold.rage.points(),
        );
        assert_eq!(r.slayer_hits, 0.);
        let mut p = 0.;
        let mut marked = 0.;
        for (next, q) in edges {
            p += q;
            assert_eq!(next.s.bt, 0);
            assert!(next.pending != Default::default());
            assert!(!next.spin.active());
            let crit = next.bleeds[1] != BleedClock::default();
            assert_eq!(next.cold > 0, crit);
            if !crit {
                continue;
            }
            marked += q;
            // Keep everything except the ICD identical for both casts.
            let cast = |mut next: Cursor| {
                let (first, [split, _]) = m.begin(&mut next, clock).unwrap();
                assert_eq!(split.action, Some(Action::Bloodbath));
                let mut edges = vec![];
                let (reward, _, _) = m
                    .resolve(&mut next, clock, None, &mut edges, first, split)
                    .unwrap();
                close(reward.gushing_applications, model.strikes.bt_crit);
                // The first Bloodbath tick is at 3 s. Both applications
                // extend the clock before any damage is due.
                assert_eq!(reward.bath, 0.);
                assert!(next.pending != Default::default());
                assert_eq!(next.cold, 0);
                edges
                    .iter()
                    .map(|e| e.probability * e.next.rage.points())
                    .sum::<f64>()
            };
            close(
                cast(Cursor { cold: 0, ..next }) - cast(next),
                cold.rage.points() * model.strikes.bt_crit,
            );
        }
        close(marked, model.strikes.bt_crit);
        close(p, 1.);
    }

    #[test]
    fn two_contacts_keep_both_prd_attempts_and_one_forced_grant() {
        let m = model(&build(&[112284, 136074, 112301, 117385]));
        let law = m.slayer.as_ref().unwrap();
        let mut c = m.initial(Rage::default());
        for _ in 0..2 {
            c.tracker = law.split(c.tracker, Action::Bloodthirst).unwrap()[1].next;
        }
        c.s.execute = 3000;
        let split = law.locked(&c, true).unwrap()[0];
        let clock = m.clock(10_000_000).unwrap();
        // Slice the last three degrees of a locked row containing two
        // hasted ticks and the even tick between them.
        c.spin = Spin {
            odd: true,
            degree: 5,
            next_tick: 300_000,
            end: 3 * m.unit,
            demise: super::super::Aura {
                stacks: 3,
                left: 12_000_000,
            },
            ..Default::default()
        };
        let split = Split {
            action: None,
            ..split
        };
        let mut edges = Vec::new();
        let (r, _) = m
            .contacts(c, clock, false, split, None, |dest, p| {
                edges.push((dest, p))
            })
            .unwrap();
        close(r.unhinged_bt, 2.);
        let strike = law.levels[0].strike[0];
        close(r.demise_grants, strike.chance(0, 2));
        let mut mass = 0.;
        let mut grant = 0.;
        for (next, p) in edges {
            let (mut sampled, mut q) = (None, 0.);
            m.contacts(
                c,
                clock,
                false,
                split,
                Some(mass + p * 0.5),
                |cursor, weight| {
                    assert!(sampled.replace(cursor).is_none());
                    q = weight;
                },
            )
            .unwrap();
            assert!(sampled == Some(next));
            assert_eq!(q, 1.);
            mass += p;
            if next.tracker.count() > 2 {
                grant += p;
                assert_eq!(next.s.sd.stacks, 1);
                assert_eq!(next.s.execute, 0);
            } else {
                assert_eq!(next.s.execute, 1500);
                assert_eq!(next.tracker.failures, 2);
            }
        }
        close(mass, 1.);
        close(grant, r.demise_grants);
    }

    #[test]
    fn vicious_contempt_checks_health_on_impact_not_at_the_start_of_the_lock() {
        let b = build(&[112284, 136074, 136448, 112281, 137004]);
        let m = model(&b);
        let law = m.slayer.as_ref().unwrap();
        let delta = 3 * law.cast().unwrap().hit[0].schedule(0).unwrap().period_us;
        let clock = m.clock(10_000_000).unwrap();
        let damage = |impact| {
            let mut c = m.initial(Rage::default());
            c.elapsed = impact - delta;
            c.reck = 12_000_000;
            let split = law.locked(&c, true).unwrap()[0];
            m.contacts(c, clock, true, split, None, |_, _| {})
                .unwrap()
                .0
                .unhinged
        };
        let at = 3 * 6_500_000;
        close(damage(at - 1), damage(at));
        close(damage(at + 1), damage(at) * (1. + b.raw(136448, 1) / 100.));
    }

    #[test]
    fn full_and_sampled_frontiers_agree_after_recklessness_and_unhinged() {
        let models = [model(&build(&[
            112284, 136074, 112301, 117385, 112281, 119139, 112271, 112270, 117407,
        ]))];
        let us = 5_000_000;
        let full = models[0].exact(us, 150_000).unwrap();
        assert_eq!(full.unhinged_bt, 0.);
        close(full.unhinged_bb, 2.);
        let sample = |n| Horizon::compare(&models, us, 48017, 2048, n).unwrap().0[0];
        let predicted = sample(4);
        assert_eq!(predicted, sample(1));
        assert!((predicted.dps - full.dps).abs() < 4. * predicted.standard_error);
    }
}
