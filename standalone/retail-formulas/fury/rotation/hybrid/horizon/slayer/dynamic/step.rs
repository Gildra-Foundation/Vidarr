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
    incoming: u64,
}
#[derive(Clone, Copy)]
struct Lane {
    x: Point,
    r: Reward,
    p: f64,
    index: usize,
    pair: bool,
}

type Emit<'a> = dyn FnMut(&Lane) -> Result<(), Failure> + 'a;

impl Lane {
    fn new(x: Point) -> Self {
        Self {
            x,
            r: Reward::default(),
            p: 1.,
            index: 0,
            pair: false,
        }
    }

    /// A draw always visits one successor with unit weight. It owns this
    /// lane until the next decision. Only exact siblings need a saved parent.
    #[inline]
    fn child<'a>(
        &'a mut self,
        q: f64,
        draw: &Option<Ticket>,
        scratch: &'a mut Option<Self>,
    ) -> &'a mut Self {
        if draw.is_some() {
            debug_assert_eq!(q, 1.);
            self
        } else {
            let child = scratch.insert(*self);
            child.p *= q;
            child
        }
    }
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
    pub(super) fn accumulate(
        &self,
        x: Point,
        mut total: Reward,
        rng: &mut Stream,
    ) -> Result<Reward, Failure> {
        let mut lane = Lane::new(x);
        while lane.x.elapsed < self.hp.length() {
            let mut draw = Some(Ticket(rng.uniform()));
            let start = lane.x.elapsed;
            let mut emitted = false;
            self.transition(&mut lane, &mut draw, &mut |end| {
                if emitted || end.p != 1. {
                    return Err(markov::Error::InvalidLaw.into());
                }
                emitted = true;
                total.add(&end.r, 1.);
                if self.alternative.is_some() {
                    let a = end.r.alternative;
                    total.alternative.damage += a.damage;
                    total.alternative.unhinged += a.unhinged;
                    total.alternative.final_damage += a.final_damage;
                    #[cfg(feature = "slayer-audit")]
                    {
                        total.alternative.blow += a.blow;
                        total.alternative.blood += a.blood;
                    }
                }
                Ok(())
            })?;
            if !emitted || lane.x.elapsed <= start || lane.x.elapsed > self.hp.length() {
                return Err(markov::Error::InvalidLaw.into());
            }
        }
        Ok(total)
    }

    pub(super) fn row(
        &self,
        x: Point,
        draw: &mut Option<Ticket>,
        mut emit: impl FnMut(Point, f64, Reward) -> Result<(), Failure>,
    ) -> Result<(), Failure> {
        self.transition(&mut Lane::new(x), draw, &mut |l| emit(l.x, l.p, l.r))
    }

    fn transition(
        &self,
        lane: &mut Lane,
        draw: &mut Option<Ticket>,
        emit: &mut Emit<'_>,
    ) -> Result<(), Failure> {
        if self.choose_rating(&lane.x) {
            // Refine this row's single ticket only at actual activation.
            // Both the foreground choice and all subsequent contacts read
            // the same rating. Exact evaluation keeps both successors.
            for (i, p) in weights([0.5, 0.5], draw).into_iter().enumerate() {
                if p == 0. {
                    continue;
                }
                let mut scratch = None;
                let branch = lane.child(p, draw, &mut scratch);
                branch.x.racial.second = i == 1;
                self.resolved(branch, draw, emit, true)?;
            }
            return Ok(());
        }
        self.resolved(lane, draw, emit, false)
    }

    fn resolved(
        &self,
        lane: &mut Lane,
        draw: &mut Option<Ticket>,
        emit: &mut Emit<'_>,
        selected: bool,
    ) -> Result<(), Failure> {
        lane.r = Reward {
            decisions: 1.,
            ..Default::default()
        };
        lane.index = 0;
        lane.pair = false;
        let x = &mut lane.x;
        let (action, duration) = self.decide(x, &mut lane.r)?;
        if self.law.racial == crate::fury::racial::RacialAction::AncestralCall
            && selected != (lane.r.racial_casts == 1.)
        {
            return Err(markov::Error::InvalidLaw.into());
        }
        let mode = self.law.timing.poll;
        // Unqueued waits include an invalidated spell on either tree,
        // along with Thane idle time and the Bladestorm lock. A spell
        // still in the queue waits for readiness without a retry.
        if action.is_none()
            && x.queued.is_none()
            && !x.racial.queued
            && matches!(mode, SlayerPoll::Distributed | SlayerPoll::Mean)
        {
            return poll::visit(
                mode,
                duration,
                self.hp.length() - x.elapsed,
                draw,
                |wait, p, draw| {
                    let mut scratch = None;
                    self.run_interval(lane.child(p, draw, &mut scratch), None, wait, draw, emit)
                },
            );
        }
        self.run_interval(lane, action, duration, draw, emit)
    }

    fn run_interval(
        &self,
        lane: &mut Lane,
        action: Option<Action>,
        duration: u64,
        draw: &mut Option<Ticket>,
        emit: &mut Emit<'_>,
    ) -> Result<(), Failure> {
        let Lane { x, r, .. } = &mut *lane;
        let m = self.model(x);
        // The entire bolt reward is conditional only on the parent and
        // its old snapshot. Only its joint *consequences* need a draw.
        if self.slayer.is_none()
            && matches!(
                action,
                Some(
                    Action::Execute
                        | Action::RagingBlow
                        | Action::CrushingBlow
                        | Action::ThunderClap
                        | Action::ThunderBlast
                )
            )
        {
            let bolt = m.lightning[usize::from(x.s.enrage > 0)];
            let forced = action == Some(Action::ThunderBlast)
                && m.blast.as_ref().is_some_and(|b| b[0].forced_lightning);
            r.lightning = (bolt.chance + f64::from(forced)) * bolt.damage;
        }
        let speed = self.law.speed(x);
        let incoming = x.tail;
        let (cuts, tail) = self.law.layout.split(incoming, action, duration)?;
        x.tail = tail;
        let band = Band {
            cuts,
            incoming,
            start: x.elapsed,
            end: (x.elapsed + duration).min(self.hp.length()),
        };
        let death = match self.law.sd {
            Some(sd) => x.sd.attempts(sd, action, speed.attack_haste)?,
            None => [(x.sd, 1., false), (x.sd, 0., false)],
        };
        // Thunder and Execute read pre-spend stats even after the
        // foreground action has mutated its successor.
        let prior = x.s;
        for ((sd, _, reset), p) in death.into_iter().zip(weights(death.map(|d| d.1), draw)) {
            if p == 0. {
                continue;
            }
            let mut scratch = None;
            let l = lane.child(p, draw, &mut scratch);
            l.pair = action == Some(Action::Bladestorm);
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
                |l, forced, draw| match action {
                    Some(
                        a @ (Action::Bloodthirst
                        | Action::Bloodbath
                        | Action::RagingBlow
                        | Action::CrushingBlow),
                    ) => self.strike(l, a, false, draw, |l, d| self.sweep(&band, l, d, emit)),
                    Some(Action::Rampage) => {
                        let outcomes = m.rampage.outcomes();
                        let w = weights(outcomes.map(|o| o.probability), draw);
                        let base = l;
                        let x = &base.x;
                        base.r.rampage_hit(
                            x,
                            m.rampage.damage[0] * self.direct(x) * x.auras.wrath(&self.law.auras),
                        );
                        #[cfg(feature = "slayer-audit")]
                        {
                            base.r.audit.rage += m.cost.points();
                            base.r.audit.rampage_spent += m.cost.points();
                        }
                        base.r.rampages = 1.;
                        base.x.s.enrage = 1000 * m.rampage.enrage_ms;
                        base.x.s.enrage_pad = 0;
                        base.x.auras.rampage(&self.law.auras)?;
                        self.anger(&mut base.x, m.cost)?;
                        self.apply(base, Action::Rampage, false, speed)?;
                        let recharge = self
                            .law
                            .timing
                            .cooldown(m.strikes.recharge, self.law.speed(&base.x));
                        for (o, q) in outcomes.into_iter().zip(w) {
                            if q == 0. {
                                continue;
                            }
                            let mut scratch = None;
                            let child = base.child(q, draw, &mut scratch);
                            child
                                .r
                                .gain(&mut child.x, m, m.cost, Rage::from_points(o.refund)?)?;
                            let s = &mut child.x.s;
                            s.debt = s
                                .debt
                                .saturating_sub(u64::from(o.restored_charges) * recharge);
                            if o.restored_charges > 0 {
                                child.x.last_charge = false;
                            }
                            if o.hack_and_slash {
                                s.hack = 3000 * m.rampage.hack_buff_ms as u32;
                            }
                            self.sweep(&band, child, draw, emit)?;
                        }
                        Ok(())
                    }
                    _ => {
                        if let Some(a) = action {
                            self.other(l, a, speed, reset || forced, band.end - band.start)?;
                            if matches!(
                                a,
                                Action::Execute | Action::ThunderClap | Action::ThunderBlast
                            ) && self.slayer.is_none()
                            {
                                let effects = m.effects(prior, Some(a), None)?;
                                let w = weights(effects.map(|e| e.probability), draw);
                                for (e, p) in effects.into_iter().zip(w) {
                                    if p > 0. {
                                        let mut scratch = None;
                                        let child = l.child(p, draw, &mut scratch);
                                        self.lightning(child, m, e, draw, |l, d| {
                                            self.sweep(&band, l, d, emit)
                                        })?;
                                    }
                                }
                                return Ok(());
                            }
                        }
                        self.sweep(&band, l, draw, emit)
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
        if let Some(a) = self
            .phases(x)
            .cast()
            .or(self.law.thunder.manual)
            .and_then(|c| c.anger)
        {
            let dt = 3 * a.reduction_us(spend)?;
            x.cooldown = x.cooldown.saturating_sub(dt);
            x.thunder.avatar_cd = x.thunder.avatar_cd.saturating_sub(dt);
        }
        Ok(())
    }

    fn dominance(
        &self,
        lane: &mut Lane,
        n: u8,
        execute: bool,
        draw: &mut Option<Ticket>,
        mut visit: impl FnMut(&mut Lane, bool, &mut Option<Ticket>) -> Result<(), Failure>,
    ) -> Result<(), Failure> {
        if n == 0 || self.slayer.is_none() {
            return visit(lane, false, draw);
        }
        let Lane { x, r, .. } = &mut *lane;
        let up = x.s.enrage > 0;
        let t = self.terms(x)?;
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
            let immediate = if self.law.timing.executioner_ms == 0 {
                chance
            } else {
                0.
            };
            r.executioner += t
                .execute
                .expected_bonus(up, x.auras.executioner(), immediate)
                * scale;
        }
        for (i, p) in weights([1. - chance, chance], draw).into_iter().enumerate() {
            if p == 0. {
                continue;
            }
            let mut scratch = None;
            let l = lane.child(p, draw, &mut scratch);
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
        lane: &mut Lane,
        a: Action,
        background: bool,
        draw: &mut Option<Ticket>,
        mut visit: impl FnMut(&mut Lane, &mut Option<Ticket>) -> Result<(), Failure>,
    ) -> Result<(), Failure> {
        let m = self.model(&lane.x);
        let t = &m.strikes;
        let speed = self.law.speed(&lane.x);
        let effects = m.effects(lane.x.s, Some(a), None)?;
        let blood = matches!(a, Action::Bloodthirst | Action::Bloodbath);
        let scale = self.direct(&lane.x);
        let direct = |terms: &[crate::fury::rotation::Effect]| {
            scale * terms.iter().map(|e| e.probability * e.damage).sum::<f64>()
        };
        let power = m.power.filter(|_| blood && lane.x.s.power.count > 0);
        let mut damage = direct(&effects) * power.map_or(1., |p| p.direct_multiplier);
        let mut other = damage;
        let mut opportunist = t.opportunist_thirds;
        if blood {
            if lane.x.fierce > 0 {
                if self.slayer.ok_or(Error::Entry)?.fierce.thirds > 0 {
                    damage *= 1. + self.fierce.extra;
                } else {
                    other *= 1. + self.fierce.extra;
                }
            }
        } else if let Some(h) = self.alternative {
            let alt = self.phases_for(h, &lane.x).snapshot(lane.x.reck > 0, false);
            opportunist = opportunist.max(alt.strikes.opportunist_thirds);
            if lane.x.s.opportunist > 0 {
                // This is the only contact where the two direct formulas
                // differ on a Blow. The reset probabilities stay identical.
                other = direct(&alt.effects(lane.x.s, Some(a), None)?);
            }
        }
        if background {
            lane.r.unhinged += damage;
            lane.r.alternative.unhinged += other;
        } else {
            lane.r.hit_both(
                if blood { Direct::Blood } else { Direct::Blow },
                damage,
                other,
            );
        }
        for (e, q) in effects
            .into_iter()
            .zip(weights(effects.map(|e| e.probability), draw))
        {
            if q == 0. {
                continue;
            }
            let mut scratch = None;
            let l = lane.child(q, draw, &mut scratch);
            let Lane { x, r, .. } = &mut *l;
            if blood {
                // Both Unhinged and foreground hits consume the old aura.
                // A critical contact then arms the next one with the same
                // outcome that feeds Cold Steel and the bleed.
                x.fierce = if e.blood_crit { self.fierce.thirds } else { 0 };
                let mut gain = m.bt_gain;
                if let Some(p) = power {
                    gain = Rage::from_points(gain.points() + p.bonus_rage.points())?;
                    x.s.power.spend()?;
                    if x.s.power.count == 0 {
                        x.power_left = 0;
                    }
                }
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
                    x.s.bt = if power.is_some() {
                        0
                    } else {
                        self.law.timing.cooldown(3 * t.gcd_ms, speed)
                    };
                }
                x.s.fresh_meat = false;
                r.gain(x, m, Rage::default(), gain)?;
                x.s.enrage = e.enrage;
                x.s.enrage_pad = e.enrage_pad;
            } else {
                x.s.hack = 0;
                x.s.opportunist = if e.reset_blow && x.s.opportunist == 0 {
                    opportunist
                } else {
                    0
                };
                if e.reset_blow {
                    self.law.speed.grant(&mut x.speed, Trigger::BlowReset)?;
                } else {
                    x.s.debt += self.law.timing.cooldown(t.recharge, speed);
                    x.last_charge = self.law.timing.whole_ms
                        && t.ready_debt > 0
                        && x.s.debt > self.law.timing.ready_debt(t.ready_debt, t.recharge, speed);
                }
                r.gain(x, m, Rage::default(), m.rb_gain)?;
            }
            self.apply(l, a, e.blood_crit, speed)?;
            if e.bolts > 0 {
                self.lightning(l, m, e, draw, &mut visit)?;
            } else if let Some(b) = m.blast.as_ref().filter(|b| blood && b[0].chance > 0.) {
                // One BT/BB charge attempt, conditionally independent of
                // the critical hit and Enrage. Even the cap refreshes.
                let p = b[0].chance;
                let [miss, hit] = weights([1. - p, p], draw);
                if miss > 0. {
                    let mut scratch = None;
                    let child = l.child(miss, draw, &mut scratch);
                    visit(child, draw)?;
                }
                if hit > 0. {
                    l.p *= hit;
                    self.law.thunder.grant(&mut l.x, 1);
                    visit(l, draw)?;
                }
            } else {
                visit(l, draw)?;
            }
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
            self.slayer_at(x),
            self.model(x),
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
        let scale = self.direct(x);
        match a {
            Action::Execute => {
                let e = m.execute.ok_or(Error::Entry)?[up];
                let spend = e.cost(x.s.rage).ok_or(Error::Stats)?;
                r.gain(x, m, spend, e.rage)?;
                self.anger(x, spend)?;
                r.executes = 1.;
                r.hit(Direct::Execute, e.expected_damage() * scale);
                #[cfg(feature = "slayer-audit")]
                {
                    r.audit.rage += spend.points();
                    r.audit.execute_spent += spend.points();
                }
                if !reset {
                    x.s.execute = self.law.timing.cooldown(e.base_cooldown_ms, speed);
                }
                if x.sd.consume() && self.slayer.is_some() {
                    let slayer = self.slayer_at(x).ok_or(Error::Entry)?;
                    let t = self.terms(x)?;
                    let k = x.auras.executioner();
                    let rules = slayer.rules;
                    r.reap += slayer.reap(x.auras.berserk(), x.reck > 0, up != 0) * scale;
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
            Action::ThunderClap | Action::ThunderBlast => {
                let (cost, gain, cd) = if a == Action::ThunderClap {
                    let c = m.clap.as_ref().ok_or(Error::Entry)?[up];
                    r.claps = 1.;
                    r.clap = c.damage * m.physical;
                    (c.cost, c.rage, c.base_cooldown_ms)
                } else {
                    let b = m.blast.as_ref().ok_or(Error::Entry)?[up];
                    r.blasts = 1.;
                    // Stormstrike and both Lightning hits bypass armor.
                    r.blast = b.damage;
                    self.law.thunder.spend(x)?;
                    (b.cost, b.rage, b.base_cooldown_ms)
                };
                r.gain(x, m, cost, gain)?;
                if cost != Rage::default() {
                    self.anger(x, cost)?;
                    #[cfg(feature = "slayer-audit")]
                    {
                        r.audit.rage += cost.points();
                        r.audit.thunder_spent += cost.points();
                    }
                }
                x.thunder.clap = self.law.timing.cooldown(cd, speed);
            }
            Action::Whirlwind => {
                r.gain(x, m, Rage::default(), m.whirlwind[0].rage)?;
                r.hit(
                    Direct::Whirlwind,
                    m.whirlwind[up].damage[..2].iter().sum::<f64>() * scale,
                );
            }
            Action::OdynsFury => {
                let spell = m.odyn.ok_or(Error::Entry)?.spell;
                r.gain(x, m, Rage::default(), spell.rage)?;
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
                let hit = self.terms(x)?.blade.as_ref().ok_or(Error::Entry)?.hit[0];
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
                let bolt = self
                    .terms(x)?
                    .blade
                    .as_ref()
                    .and_then(|b| b.bolt)
                    .ok_or(Error::Entry)?[up];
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
mod storm;

#[cfg(test)]
mod tests {
    use super::super::tests::{model, thane};
    use super::*;

    #[test]
    fn exact_siblings_keep_the_parent_and_draws_reuse_its_storage() {
        let mut lane = Lane::new(Point::default());
        let mut scratch = None;
        for q in [0.25, 0.75] {
            let child = lane.child(q, &None, &mut scratch);
            assert_eq!(child.p, q);
            assert_eq!(child.x.elapsed, 0);
            child.x.elapsed = 99;
        }
        lane.child(1., &Some(Ticket(0.3)), &mut scratch).x.elapsed = 1;
        assert_eq!((lane.p, lane.x.elapsed), (1., 1));
    }

    #[test]
    fn reusing_a_lane_matches_a_fresh_row_at_each_decision() {
        for mut h in [
            model(&[112224, 112275, 112284, 112281, 112301, 117407, 136074]),
            thane(&[112205, 112281, 112285, 117382, 117413, 137472]),
        ] {
            h.set_variable_timing(SlayerTiming::M70).unwrap();
            let law = h.variable.as_ref().unwrap();
            let v = law.view(&h, Health::new(120_000_000).unwrap()).unwrap();
            let mut rng = Stream::new(55103, 0);
            let mut lane = Lane::new(Point::default());
            v.open(
                0,
                &mut Some(Ticket(rng.uniform())),
                &mut Reward::default(),
                |x, _| lane.x = x,
            )
            .unwrap();
            while lane.x.elapsed < v.hp.length() {
                let u = rng.uniform();
                let mut next = None;
                v.row(lane.x, &mut Some(Ticket(u)), |x, p, r| {
                    assert!(next.replace((x, p, r)).is_none());
                    Ok(())
                })
                .unwrap();
                let (x, p, r) = next.unwrap();
                let start = lane.x.elapsed;
                let mut count = 0;
                v.transition(&mut lane, &mut Some(Ticket(u)), &mut |end| {
                    count += 1;
                    assert_eq!((end.p, end.r.damage, end.r.decisions), (p, r.damage, 1.));
                    Ok(())
                })
                .unwrap();
                assert_eq!(count, 1);
                assert!(x == lane.x && x.elapsed > start);
            }
        }
    }
}
