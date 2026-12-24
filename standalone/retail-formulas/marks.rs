//! Marksmanship control. No pet, procs or queue latency.
//! Use only for the explicit policy in tests/marks.simc.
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
        // Sniper Training only multiplies the two foreground shots.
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
        Ok(Self {
            auto,
            swing: (3000. / haste) as Ms,
            arcane: shot(ARCANE, 1.)?,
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
            casting: None,
            next_auto: None,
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
    casting: Option<Ms>,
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
        while let Some(hit) = self.pending.pop_due(now)? {
            out.emit(Event {
                source: self.source,
                target,
                kind: Kind::Damage,
                spell: hit.spell,
                amount: hit.amount,
            })?;
        }
        let after = |ms| now.checked_add(ms).ok_or(Error::Duration);
        if self.next_auto == Some(now) {
            self.pending.schedule(after(p.auto.travel)?, p.auto)?;
            self.next_auto = Some(after(p.swing)?);
        }
        if self.casting == Some(now) {
            self.casting = None;
            self.focus = (self.focus + p.gain).min(100.);
            self.pending.schedule(after(p.steady.travel)?, p.steady)?;
        }
        if self.ready == now {
            if self.focus >= p.cost {
                self.focus -= p.cost;
                self.spends += 1;
                self.pending.schedule(after(p.arcane.travel)?, p.arcane)?;
                self.ready = after(p.arcane.gcd)?;
            } else {
                self.casting = Some(after(p.cast)?);
                self.ready = after(p.cast.max(p.steady.gcd))?;
            }
        }
        Ok([
            Some(self.ready),
            self.next_auto,
            self.casting,
            self.pending.next_event(),
        ]
        .into_iter()
        .flatten()
        .min())
    }
}
