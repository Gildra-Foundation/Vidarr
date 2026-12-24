//! Controlled Marksmanship and the supported subset of native Sentinel ST.
//! No pet, equipment procs or queue latency.
use crate::Lifetime;
use retail_combat::charges::Pool;
const AIMED: u32 = 19434;

#[derive(Clone, Copy, Debug)]
pub struct Sentinel {
    critical: bool,
}

impl Sentinel {
    /// Allow only the checked subset, including grants and the hero selector.
    pub fn decode(code: &str) -> Result<Self, Error> {
        let build = crate::loadout::decode_simc(254, code).map_err(|_| Error::Unsupported)?;
        let mut entries: Vec<_> = build
            .active
            .iter()
            .map(|x| (x.talent().entry, x.rank()))
            .collect();
        let critical = entries.contains(&(128375, 1));
        entries.retain(|e| *e != (128375, 1));
        entries.sort_unstable();
        if entries
            != [
                (117573, 1),
                (123345, 1),
                (126488, 1),
                (128399, 1),
                (128404, 1),
            ]
        {
            return Err(Error::Unsupported);
        }
        Ok(Self { critical })
    }
}

struct Aimed {
    shot: Shot,
    cost: f64,
    cast: Ms,
    charges: Pool,
    reduction: Ms,
    precise_duration: Ms,
    mark_duration: Ms,
    mark_bonus: f64,
}

#[derive(Clone, Copy, PartialEq)]
enum Cast {
    Steady,
    Aimed,
}

use crate::{ratings::Ratings, spell, Cost, Op, Stats, Value};
use retail_combat::{pending::Pending, Actor, Error, Event, Kind, Ms, Output, Sink, Unit, Window};

const ARCANE: u32 = 185358;
const STEADY: u32 = 56641;

#[derive(Clone, Copy)]
struct Shot {
    spell: u32,
    amount: f64,
    travel: Ms,
    gcd: Ms,
}

pub struct Plan {
    aimed: Option<Aimed>,
    auto: Shot,
    swing: Ms,
    arcane: Shot,
    steady: Shot,
    cost: f64,
    gain: f64,
    cast: Ms,
    regen: f64,
}

impl Plan {
    /// Level 90 human, three-second bow, no other primary stats or buffs.
    /// Ratings are totals before The Human Spirit. Boss mitigation is 30%.
    pub fn human_bow(
        agility: u32,
        min_plus_max: u32,
        ratings: Ratings,
        yards: f64,
    ) -> Result<Self, Error> {
        Self::prepare(agility, min_plus_max, ratings, yards, None)
    }

    pub fn sentinel_bow(
        agility: u32,
        min_plus_max: u32,
        ratings: Ratings,
        yards: f64,
        build: Sentinel,
    ) -> Result<Self, Error> {
        Self::prepare(agility, min_plus_max, ratings, yards, Some(build))
    }

    fn prepare(
        agility: u32,
        min_plus_max: u32,
        ratings: Ratings,
        yards: f64,
        build: Option<Sentinel>,
    ) -> Result<Self, Error> {
        if !(1.0..=40.).contains(&yards) || min_plus_max == 0 {
            return Err(Error::Unsupported);
        }
        let bonus = ratings.human().map_err(|_| Error::InvalidAmount)?;
        let stats = Stats {
            effective_ap: 620. + f64::from(agility) + f64::from(min_plus_max),
            mastery_points: 8. + bonus.mastery_points,
            ..Stats::default()
        };
        let get = |id| spell(id).ok_or(Error::Unavailable);
        let value = |id, idx, op| {
            let effect = get(id)?
                .effects()
                .find(|e| e.effect.index == idx)
                .ok_or(Error::Unavailable)?;
            match effect.evaluate(stats) {
                Ok(Value::Number(actual, x)) if actual == op => Ok(x),
                _ => Err(Error::Unavailable),
            }
        };
        let haste = 1. + bonus.haste;
        let common = (1. + bonus.damage_versatility) * (1. + (0.10 + bonus.crit).min(1.));
        let multiplier = common * (1. + value(193468, 2, Op::Mastery)?);
        // A three-second bow contributes AP * 3 / 6 plus mean weapon damage.
        // Sniper Training only multiplies foreground shots.
        let auto = Shot {
            spell: 75,
            amount: stats.effective_ap * 0.5 * value(75, 1, Op::WeaponFraction)? * common * 0.70,
            travel: (yards * 1000. / get(75)?.yards_per_second.ok_or(Error::Unavailable)?) as Ms,
            gcd: 0,
        };
        let shot = |id, mitigation: f64| -> Result<Shot, Error> {
            let s = get(id)?;
            Ok(Shot {
                spell: id,
                amount: value(id, 1, Op::Damage)? * multiplier * mitigation,
                travel: (yards * 1000. / s.yards_per_second.ok_or(Error::Unavailable)?) as Ms,
                gcd: ((s.timing.gcd_ms.ok_or(Error::Unavailable)? as f64 / haste) as Ms).max(750),
            })
        };
        let Cost::Fixed {
            resource: "Focus",
            amount: cost,
            ..
        } = get(ARCANE)?.cost
        else {
            return Err(Error::Unavailable);
        };
        let cast =
            (get(STEADY)?.timing.cast_ms.ok_or(Error::Unavailable)? as f64 / haste).round() as Ms;
        let mut arcane = shot(ARCANE, 1.)?;
        let mut cost = cost;
        let aimed = if let Some(build) = build {
            let aimed = get(AIMED)?;
            let Cost::Fixed {
                resource: "Focus",
                amount,
                ..
            } = aimed.cost
            else {
                return Err(Error::Unavailable);
            };
            let charges = aimed.timing.charges.ok_or(Error::Unavailable)?;
            let duration = |id| match get(id)?.timing.duration {
                Some(Lifetime::Finite(t)) => Ok(t),
                _ => Err(Error::Unavailable),
            };
            let crit = 0.10 + bonus.crit;
            let extra = if build.critical {
                value(1277572, 1, Op::Flat)? / 100.
            } else {
                0.
            };
            arcane.amount *= value(260242, 1, Op::Multiplier)? * (1. + (crit + extra).min(1.))
                / (1. + crit.min(1.));
            cost *= value(260242, 3, Op::Multiplier)?;
            // Each empowered impact supplies one independent mark opportunity.
            // With this talent set the mark never changes the next action.
            Some(Aimed {
                shot: shot(AIMED, 0.70)?,
                cost: amount,
                cast: (aimed.timing.cast_ms.ok_or(Error::Unavailable)? as f64 / haste).round()
                    as Ms,
                charges: Pool::new(charges.count, (charges.recharge_ms as f64 / haste) as Ms)?,
                reduction: (value(STEADY, 2, Op::Seconds)? * 1000.).round() as Ms,
                precise_duration: duration(260242)?,
                mark_duration: duration(1253601)?,
                mark_bonus: value(1219616, 1, Op::Fraction)?
                    * (value(1253601, 1, Op::Multiplier)? - 1.),
            })
        } else {
            None
        };
        Ok(Self {
            aimed,
            auto,
            swing: (3000. / haste).round() as Ms,
            arcane,
            steady: shot(STEADY, 0.70)?,
            cost,
            gain: value(77443, 1, Op::Resource)?,
            cast,
            regen: 5. * haste,
        })
    }

    pub fn start(&self, source: Unit) -> Marks<'_> {
        Marks {
            plan: self,
            source,
            focus: 100.,
            updated: 0,
            ready: 0,
            casting: self.aimed.as_ref().map(|_| (0, Cast::Aimed)),
            next_auto: self.aimed.as_ref().map(|_| 100),
            pool: self.aimed.as_ref().map(|a| a.charges.clone()),
            precise_until: 0,
            mark_until: 0,
            pending: Pending::default(),
            spends: 0,
        }
    }
}

pub struct Marks<'a> {
    next_auto: Option<Ms>,
    plan: &'a Plan,
    source: Unit,
    focus: f64,
    updated: Ms,
    ready: Ms,
    casting: Option<(Ms, Cast)>,
    pool: Option<Pool>,
    precise_until: Ms,
    mark_until: Ms,
    pending: Pending<Shot, 4>,
    spends: usize,
}

impl Marks<'_> {
    /// Enable the repeating background action before the first step.
    pub fn with_auto_shot(mut self) -> Self {
        self.next_auto = Some(100);
        self
    }
    pub fn spends(&self) -> usize {
        self.spends
    }
    pub fn focus(&self) -> f64 {
        self.focus
    }
}

impl Actor for Marks<'_> {
    fn step<S: Sink>(
        &mut self,
        now: Ms,
        w: &Window<'_>,
        out: &mut Output<'_, S>,
    ) -> Result<Option<Ms>, Error> {
        let [target] = w.phase.enemies[..] else {
            return Err(Error::Unsupported);
        };
        if w.phase.moving || w.end != w.encounter_end || w.start != 0 {
            return Err(Error::Unsupported);
        }
        let p = self.plan;
        self.focus = (self.focus + (now - self.updated) as f64 * p.regen / 1000.).min(100.);
        self.updated = now;
        let after = |ms| now.checked_add(ms).ok_or(Error::Duration);
        while let Some(hit) = self.pending.pop_due(now)? {
            if let Some(a) = &p.aimed {
                match hit.spell {
                    ARCANE => self.mark_until = after(a.mark_duration)?,
                    AIMED => self.mark_until = 0,
                    _ => {}
                }
            }
            out.emit(Event {
                source: self.source,
                target,
                kind: Kind::Damage,
                spell: hit.spell,
                amount: hit.amount,
            })?;
        }
        if self.next_auto == Some(now) {
            self.pending.schedule(after(p.auto.travel)?, p.auto)?;
            self.next_auto = Some(after(p.swing)?);
        }
        if let Some(pool) = &mut self.pool {
            pool.advance(now)?;
        }
        if let Some((_, kind)) = self.casting.filter(|(t, _)| *t == now) {
            self.casting = None;
            let shot = match kind {
                Cast::Steady => {
                    self.focus = (self.focus + p.gain).min(100.);
                    if let (Some(pool), Some(a)) = (&mut self.pool, &p.aimed) {
                        pool.reduce(a.reduction)?;
                    }
                    p.steady
                }
                Cast::Aimed => {
                    let a = p.aimed.as_ref().ok_or(Error::Unavailable)?;
                    self.pool.as_mut().ok_or(Error::Unavailable)?.spend()?;
                    self.focus -= a.cost;
                    self.spends += 1;
                    self.precise_until = after(a.precise_duration)?;
                    let mut shot = a.shot;
                    if now < self.mark_until {
                        shot.amount *= 1. + a.mark_bonus;
                    }
                    shot
                }
            };
            self.pending.schedule(after(shot.travel)?, shot)?;
        }
        if self.ready == now {
            if (p.aimed.is_none() || now < self.precise_until) && self.focus >= p.cost {
                self.precise_until = 0;
                self.focus -= p.cost;
                self.spends += 1;
                self.pending.schedule(after(p.arcane.travel)?, p.arcane)?;
                self.ready = after(p.arcane.gcd)?;
            } else {
                // cooldown_t::start sets ready one millisecond after an
                // empty pool recharges. A queued cast occupies that delay.
                let queued = match (&p.aimed, &self.pool) {
                    (Some(a), Some(pool)) if self.focus >= a.cost => {
                        let wait = if pool.available() > 0 {
                            0
                        } else {
                            pool.next_recharge().ok_or(Error::Unavailable)? - now + 1
                        };
                        (wait <= 250).then_some((Cast::Aimed, a.cast, a.shot.gcd, wait))
                    }
                    _ => None,
                };
                let (kind, cast, gcd, wait) =
                    queued.unwrap_or((Cast::Steady, p.cast, p.steady.gcd, 0));
                self.casting = Some((after(wait + cast)?, kind));
                self.ready = after(wait + cast.max(gcd))?;
            }
        }
        Ok([
            Some(self.ready),
            self.next_auto,
            self.casting.map(|(t, _)| t),
            self.pending.next_event(),
        ]
        .into_iter()
        .flatten()
        .min())
    }
}
