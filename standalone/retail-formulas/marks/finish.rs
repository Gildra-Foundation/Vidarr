//! Sentinel execute-phase crit snapshots and Master Marksman residual damage.
use super::*;

pub const BLEED: u32 = 269576;
// Private event headers only, stripped before publishing individual hits.
// All internal source keys fit in bits 0..17. Bits 18..24 hold
// Stargazer, 25..29 Bullseye, 30 Trueshot at release, 31 at impact.
pub(super) const LAUNCH: u32 = 1 << 30;
const IMPACT: u32 = 1 << 31;
pub(super) fn state(id: u32) -> usize {
    (id >> 30) as usize
}
pub(super) fn kind(id: u32) -> usize {
    match base(id) {
        75 => 2,
        ARCANE => 1,
        _ => 0,
    }
}
const STAR_SHIFT: u32 = 18;
const STAR_MASK: u32 = 127 << STAR_SHIFT;
pub(super) fn star_header(n: u16) -> u32 {
    u32::from(n) << STAR_SHIFT
}
const STACK_SHIFT: u32 = 25;
const STACK_MASK: u32 = 31 << STACK_SHIFT;
pub(super) fn base(id: u32) -> u32 {
    id & !(STAR_MASK | STACK_MASK | LAUNCH | IMPACT)
}

#[derive(Default)]
pub(super) struct Bullseye {
    pub stacks: u16,
    expires: Ms,
    ready: Ms,
}

#[derive(Clone, Copy)]
struct Buff {
    threshold: f64,
    duration: Ms,
    cooldown: Ms,
    max: u16,
}
#[derive(Clone, Copy)]
pub(super) struct Residual {
    unnatural: Option<class::Unnatural>,
    ticks: u32,
    interval: Ms,
}
#[derive(Default, Clone, Copy)]
struct Scale {
    chance: f64,
    factor: f64,
    deposit: f64,
    star_factor: f64,
    star_deposit: f64,
}

#[derive(Clone)]
pub(super) struct Finish {
    buff: Option<Buff>,
    pub stars: Option<StackRule>,
    pub bleed: Option<Residual>,
    scales: Box<[[[Scale; 32]; 2]; 4]>,
}

impl Finish {
    pub fn new(
        build: Sentinel,
        unnatural: Option<class::Unnatural>,
        crit: f64,
        auto: f64,
        bonus: f64,
        t: &Trueshot,
    ) -> Result<Self, Error> {
        let get = |id| spell(id).ok_or(Error::Unavailable);
        let duration = |id| match get(id)?.timing.duration {
            Some(Lifetime::Finite(d)) => Ok(d),
            _ => Err(Error::Unavailable),
        };
        let mut star = 0.;
        let stars = if build.hero.stars {
            let aura = get(1253750)?;
            let e = aura
                .effects()
                .find(|e| e.effect.index == 1)
                .ok_or(Error::Unavailable)?;
            let factor = e.critical_bonus_factor(AIMED).ok_or(Error::Unavailable)?;
            for id in [ARCANE, STEADY, KILL, 257045, explosive::ID, volley::DAMAGE] {
                if e.critical_bonus_factor(id) != Some(factor) {
                    return Err(Error::Unavailable);
                }
            }
            if e.critical_bonus_factor(75).is_some() {
                return Err(Error::Unavailable);
            }
            star = factor - 1.;
            Some(StackRule::new(
                aura.max_stacks
                    .filter(|&n| n <= 127)
                    .ok_or(Error::Unavailable)?,
                duration(aura.id)?,
            )?)
        } else {
            None
        };
        let mut delta = 0.;
        let buff = if build.bullseye {
            let driver = get(204089)?;
            let trigger = driver
                .effects
                .iter()
                .find(|e| e.index == 1 && e.trigger == 204090)
                .ok_or(Error::Unavailable)?;
            let aura = get(trigger.trigger)?;
            let effect = aura
                .effects()
                .find(|e| e.effect.index == 1)
                .ok_or(Error::Unavailable)?;
            delta = effect
                .critical_chance_delta(AIMED)
                .ok_or(Error::Unavailable)?;
            for id in [
                75,
                ARCANE,
                STEADY,
                KILL,
                257045,
                explosive::ID,
                volley::DAMAGE,
            ] {
                if effect.critical_chance_delta(id) != Some(delta) {
                    return Err(Error::Unavailable);
                }
            }
            Some(Buff {
                threshold: trigger.value,
                duration: duration(aura.id)?,
                cooldown: driver.timing.internal_ms.ok_or(Error::Unavailable)?,
                max: aura
                    .max_stacks
                    .filter(|&s| s > 0 && s <= 31)
                    .ok_or(Error::Unavailable)?,
            })
        } else {
            None
        };
        let mut fraction = 0.;
        let bleed = if build.master {
            fraction = get(260309)?
                .effects
                .iter()
                .find(|e| e.index == 1)
                .ok_or(Error::Unavailable)?
                .value
                / 100.;
            let duration = duration(BLEED)?;
            let interval = (get(BLEED)?
                .effects
                .iter()
                .find(|e| e.index == 1)
                .ok_or(Error::Unavailable)?
                .period
                * 1000.)
                .round() as Ms;
            if interval == 0 || duration == 0 || duration % interval != 0 {
                return Err(Error::Duration);
            }
            Some(Residual {
                unnatural,
                interval,
                ticks: u32::try_from(duration / interval).map_err(|_| Error::Duration)?,
            })
        } else {
            None
        };
        // These controls do not select Critical Precision. The only separate
        // chance is for auto shots, which do not trigger either proc.
        let mut scales = Box::new([[[Scale::default(); 32]; 2]; 4]);
        for (i, rows) in scales.iter_mut().enumerate() {
            let (extra, multiplier) = t.crit_state[i];
            for (j, row) in rows.iter_mut().enumerate() {
                let c = crit + extra + if j == 1 { auto } else { 0. };
                let b = multiplier * if j == 1 { 1. } else { bonus };
                for (stacks, s) in row.iter_mut().enumerate() {
                    let chance = (c + stacks as f64 * delta).min(1.);
                    let expected = 1. + chance * b;
                    *s = Scale {
                        chance,
                        factor: expected / (1. + c.min(1.) * b),
                        deposit: fraction * (1. + b) / expected,
                        star_factor: chance * b * star / (1. + c.min(1.) * b),
                        star_deposit: fraction * b * star / (1. + c.min(1.) * b),
                    };
                }
            }
        }
        Ok(Self {
            buff,
            stars,
            bleed,
            scales,
        })
    }
    pub fn resolve(
        &self,
        id: u32,
        amount: f64,
        now: Ms,
        bleed: Option<&mut Bleed>,
    ) -> Result<f64, Error> {
        let auto = base(id) == 75;
        let s =
            self.scales[state(id)][usize::from(auto)][((id & STACK_MASK) >> STACK_SHIFT) as usize];
        let n = if auto {
            0.
        } else {
            f64::from((id & STAR_MASK) >> STAR_SHIFT)
        };
        let adjusted = amount * (s.factor + n * s.star_factor);
        if let Some(b) = bleed.filter(|_| !auto && base(id) != storm::KEY) {
            if b.crit.roll(s.chance) {
                let delay = b.delay.delay(30, 5, 1, Ms::MAX);
                b.queue.schedule(
                    now.checked_add(delay).ok_or(Error::Duration)?,
                    if n == 0. {
                        adjusted * s.deposit
                    } else {
                        amount * (s.factor * s.deposit + n * s.star_deposit)
                    },
                )?;
            }
        }
        Ok(adjusted)
    }
}

impl Bullseye {
    pub fn expire(&mut self, now: Ms) {
        if now >= self.expires {
            self.stacks = 0;
        }
    }
    pub fn header(&self) -> u32 {
        u32::from(self.stacks) << STACK_SHIFT
    }
    fn hit(&mut self, now: Ms, w: &Window<'_>, id: u32, p: &Finish) -> Result<(), Error> {
        if let Some(buff) = p.buff {
            if !matches!(base(id), 75 | explosive::ID)
                && now >= self.ready
                && w.linear_boss_percent(now) < buff.threshold
            {
                self.ready = now.checked_add(buff.cooldown).ok_or(Error::Duration)?;
                self.expires = now.checked_add(buff.duration).ok_or(Error::Duration)?;
                self.stacks = (self.stacks + 1).min(buff.max);
            }
        }
        Ok(())
    }
}

pub(super) struct Bleed {
    config: Residual,
    queue: Pending<f64, 8>,
    crit: Stream,
    delay: Stream,
    next: Option<Ms>,
    remaining: u32,
    amount: f64,
}
impl Bleed {
    pub fn new(config: Residual, seed: u64, trial: u64) -> Self {
        Self {
            config,
            queue: Pending::default(),
            crit: Stream::new(seed ^ 260309, trial),
            delay: Stream::new(seed ^ BLEED as u64, trial),
            next: None,
            remaining: 0,
            amount: 0.,
        }
    }
    pub fn next_event(&self) -> Option<Ms> {
        match (self.next, self.queue.next_event()) {
            (Some(x), Some(y)) => Some(x.min(y)),
            (a, b) => a.or(b),
        }
    }
    fn apply(&mut self, now: Ms, amount: f64) -> Result<(), Error> {
        let total = self.amount * self.remaining as f64 + amount;
        self.remaining = self.config.ticks + u32::from(self.next.is_some());
        self.amount = total / self.remaining as f64;
        if self.next.is_none() {
            self.next = Some(
                now.checked_add(self.config.interval)
                    .ok_or(Error::Duration)?,
            );
        }
        Ok(())
    }
    // A batch can settle these events lazily because the residual cannot
    // change the shot clock, stack count or any other proc in this build.
    pub fn drain(
        &mut self,
        through: Ms,
        end: Ms,
        mut emit: impl FnMut(f64) -> Result<(), Error>,
    ) -> Result<(), Error> {
        while let Some(at) = self.next_event().filter(|&t| t <= through) {
            if self.next == Some(at) {
                let factor = self.config.unnatural.map_or(1., |u| {
                    u.factor(100. * end.saturating_sub(at) as f64 / end as f64)
                });
                emit(self.amount * factor)?;
                self.remaining -= 1;
                self.next = if self.remaining == 0 {
                    None
                } else {
                    Some(
                        at.checked_add(self.config.interval)
                            .ok_or(Error::Duration)?,
                    )
                };
            }
            while let Some(amount) = self.queue.pop_due(at)? {
                self.apply(at, amount)?;
            }
        }
        Ok(())
    }
}

impl<'a> Marks<'a> {
    // Sentinel trueshot_ready, outside DungeonRoute. This decision only
    // uses deterministic stacks and cooldowns, never a candidate's damage.
    pub(super) fn use_trueshot(&self, now: Ms, remaining: Ms, t: &Trueshot) -> bool {
        let Some(buff) = self.plan.finish.as_ref().and_then(|p| p.buff) else {
            return true;
        };
        let explosive = self.explosive_ready.saturating_sub(now);
        now < 10000
            || remaining < 25000
            || ((remaining > t.cooldown.saturating_add(10000) || self.bullseye.stacks == buff.max)
                && (explosive == 0 || explosive >= 15000))
    }

    /// Trace diagnostic. Entries are delayed residual applications in time order.
    pub fn replay_bleed(mut self, applications: &'a [(Ms, f64)]) -> Self {
        self.deposits = Some(applications);
        self
    }
    pub fn bullseye_stacks(&self) -> u16 {
        self.bullseye.stacks
    }
    pub(super) fn settle<S: Sink>(
        &mut self,
        now: Ms,
        end: Ms,
        target: Unit,
        out: &mut Output<'_, S>,
    ) -> Result<(), Error> {
        self.bullseye.expire(now);
        if let Some(b) = &mut self.bleed {
            b.drain(now, end, |amount| {
                out.emit(Event {
                    source: self.source,
                    target,
                    kind: Kind::Damage,
                    spell: BLEED,
                    amount,
                })
            })?;
            if let Some(rows) = &mut self.deposits {
                while let Some(&(t, amount)) = rows.first().filter(|x| x.0 == now) {
                    b.apply(t, amount)?;
                    *rows = &rows[1..];
                }
            }
        }
        Ok(())
    }
    pub(super) fn impact<S: Sink>(
        &mut self,
        now: Ms,
        w: &Window<'_>,
        mut event: Event,
        out: &mut Output<'_, S>,
    ) -> Result<(), Error> {
        if self.ts_end.is_some() {
            event.spell |= IMPACT;
        }
        if !self.plan.batch {
            if let Some(t) = &self.plan.trueshot {
                event.amount *= t.crit[state(event.spell)][kind(event.spell)];
            }
        }
        if let Some(p) = &self.plan.finish {
            self.bullseye.hit(now, w, event.spell, p)?;
            event.spell |= star_header(self.stargazer_stacks());
            if !self.plan.batch {
                let bleed = if self.deposits.is_none() {
                    self.bleed.as_mut()
                } else {
                    None
                };
                event.amount = p.resolve(event.spell, event.amount, now, bleed)?;
            }
        }
        if !self.plan.batch {
            event.spell = match base(event.spell) {
                batch::PLAIN_ARCANE => ARCANE,
                storm::KEY => storm::DAMAGE,
                id => id,
            };
        }
        out.emit(event)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn bullseye_uses_strict_threshold_and_freezes_the_release_stack() {
        let data = include_str!("../tests/finish_trace.txt");
        let build = Sentinel::decode(data.split_whitespace().next().unwrap()).unwrap();
        let plan = Plan::sentinel_bow(
            122,
            549,
            Ratings::secondary([700., 800., 550., 350.]),
            40.,
            build,
        )
        .unwrap();
        let p = plan.finish.unwrap();
        let phase = retail_combat::Phase {
            duration: 100000,
            moving: false,
            in_melee: false,
            enemies: vec![1],
        };
        let w = Window {
            encounter_end: phase.duration,
            start: 0,
            end: phase.duration,
            phase: &phase,
        };
        let mut b = Bullseye::default();
        for (now, id) in [(80000, AIMED), (80001, 75), (80002, explosive::ID)] {
            b.hit(now, &w, id, &p).unwrap();
        }
        assert_eq!(b.stacks, 0);
        b.hit(80003, &w, AIMED, &p).unwrap();
        let shot = b.header() | AIMED;
        b.hit(80102, &w, shot, &p).unwrap();
        assert_eq!(b.stacks, 1);
        b.hit(80103, &w, shot, &p).unwrap();
        assert_eq!(b.stacks, 2);
        let before = p.resolve(shot, 100., 80103, None).unwrap();
        b.expire(86102);
        assert_eq!(b.stacks, 2);
        b.expire(86103);
        assert_eq!(b.stacks, 0);
        assert!(before > 100.);
        assert_eq!(p.resolve(shot, 100., 86103, None).unwrap(), before);
    }

    #[test]
    fn residual_ticks_before_simultaneous_refresh_and_keeps_cadence() {
        let mut b = Bleed::new(
            Residual {
                unnatural: None,
                ticks: 3,
                interval: 2000,
            },
            1,
            0,
        );
        b.queue.schedule(30, 30.).unwrap();
        b.queue.schedule(2030, 60.).unwrap();
        let mut ticks = Vec::new();
        b.drain(8029, 12000, |amount| {
            ticks.push(amount);
            Ok(())
        })
        .unwrap();
        assert_eq!(ticks, [10., 20., 20.]);
        assert_eq!(b.next_event(), Some(8030));
        b.drain(10030, 12000, |amount| {
            ticks.push(amount);
            Ok(())
        })
        .unwrap();
        assert_eq!(ticks, [10., 20., 20., 20., 20.]);
        assert_eq!(b.next_event(), None);
    }
}
