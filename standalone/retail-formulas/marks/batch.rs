//! Reuse each channel trajectory only inside one encounter, trial range and seed.
//! Omnium needs identical crit to share the residual application timeline.
use super::{finish, Plan, AIMED, ARCANE, STEADY};
use retail_combat::{
    batch,
    trials::{Accumulator, Estimate},
    Encounter, Error, Event, Kind, Ms, Sink,
};
use std::{collections::BTreeMap, num::NonZeroUsize};

// Private aliases below the first supported spell ID.
pub(super) const PLAIN_KILL: u32 = 1;
pub(super) const PLAIN_ARCANE: u32 = 2;

#[derive(Clone)]
struct Candidate {
    index: usize,
    damage: [f64; 12],
    crit: [[f64; 3]; 4],
    finish: Option<finish::Finish>,
    runes: Option<super::omnium::Factors>,
    total: f64,
    stats: Accumulator,
}

struct Group {
    timeline: Plan,
    candidates: Vec<Candidate>,
}

struct Apply<'a> {
    end: Ms,
    candidates: &'a mut [Candidate],
    unsupported: bool,
    residuals: Vec<Option<finish::Residuals>>,
}
impl Sink for Apply<'_> {
    fn record(&mut self, now: Ms, event: Event) {
        let rune = matches!(event.spell, super::omnium::FIRE | super::omnium::DOT);
        let index = match (event.kind, finish::base(event.spell)) {
            (Kind::Damage, _) if rune => 0,
            (Kind::Damage, 75) => 0,
            (Kind::Damage, ARCANE) => 1,
            (Kind::Damage, STEADY) => 2,
            (Kind::Damage, AIMED) => 3,
            (Kind::Damage, 257045) => 4,
            (Kind::Damage, PLAIN_ARCANE) => 5,
            (Kind::Damage, super::explosive::ID) => 6,
            (Kind::Damage, PLAIN_KILL) => 7,
            (Kind::Damage, super::KILL) => 8,
            (Kind::Damage, super::volley::DAMAGE) => 9,
            (Kind::Damage, super::storm::KEY) => 10,
            (Kind::Damage, super::chakram::KEY) => 11,
            _ => {
                self.unsupported = true;
                return;
            }
        };
        // Preserve the single-candidate multiplication and summation order,
        // including the mark multiplier captured at launch.
        for (c, b) in self.candidates.iter_mut().zip(&mut self.residuals) {
            let mut amount = c.damage[index] * event.amount;
            if let Some(r) = &c.runes {
                amount *= r.factor(event.spell);
            }
            amount *= c.crit[finish::state(event.spell)][finish::kind(event.spell)];
            if let Some(p) = &c.finish {
                if let Some(dots) = b {
                    if dots
                        .drain(now, self.end, |_, x| {
                            c.total += x;
                            Ok(())
                        })
                        .is_err()
                    {
                        self.unsupported = true;
                        return;
                    }
                }
                if rune {
                    let Some(r) = &c.runes else {
                        self.unsupported = true;
                        return;
                    };
                    c.total += event.amount * r.vers;
                    continue;
                }
                let Ok(adjusted) = p.resolve(event.spell, amount, now, b.as_mut()) else {
                    self.unsupported = true;
                    return;
                };
                amount = adjusted;
            }
            c.total += amount;
        }
    }
}

/// All plans must be checked channel builds. Every group is local to this call.
/// Revisit the key before allowing effects that feed damage back into timing.
pub fn score(
    fight: &Encounter,
    plans: Vec<Plan>,
    workers: NonZeroUsize,
    count: u64,
    seed: u64,
) -> Result<Vec<Estimate>, Error> {
    if count < 2 {
        return Err(Error::TrialCount);
    }
    // Rating procs change the cast timeline. Run those plans independently
    // alongside the groups that can safely share a trajectory.
    enum Job {
        Shared(Group),
        Independent(usize, Plan),
    }
    let mut jobs = Vec::new();
    let mut groups = BTreeMap::new();
    for (index, mut plan) in plans.into_iter().enumerate() {
        if plan.venom.is_some() {
            jobs.push(Job::Independent(index, plan));
            continue;
        }
        let rapid = plan.rapid.as_mut().ok_or(Error::Unsupported)?;
        let aimed = plan.aimed.as_mut().ok_or(Error::Unsupported)?;
        let damage = [
            plan.auto.amount,
            plan.arcane.amount,
            plan.steady.amount,
            aimed.shot.amount,
            rapid.tick.amount,
            plan.plain.amount,
            plan.explosive.as_ref().map_or(0., |x| x.tick.amount),
            plan.kill.as_ref().map_or(0., |k| k.shots[0].amount),
            plan.kill.as_ref().map_or(0., |k| k.shots[1].amount),
            plan.volley.as_ref().map_or(0., |v| v.tick.amount),
            plan.storm.as_ref().map_or(0., |v| v.tick.amount),
            plan.chakram.as_ref().map_or(0., |v| v.tick.amount),
        ];
        let crit = plan.trueshot.as_ref().map_or([[1.; 3]; 4], |t| t.crit);
        plan.batch = true;
        // Replace base damage with a unit coefficient for the shared event sink.
        plan.auto.amount = 1.;
        plan.arcane.amount = 1.;
        // Private sink only. Separate unbuffed Unload from enhanced Arcane
        // Shot because Critical Precision changes their ratio across gear.
        plan.plain.spell = PLAIN_ARCANE;
        plan.plain.amount = 1.;
        plan.steady.amount = 1.;
        aimed.shot.amount = 1.;
        rapid.tick.amount = 1.;
        if let Some(x) = &mut plan.explosive {
            x.tick.amount = 1.;
        }
        if let Some(k) = &mut plan.kill {
            k.shots[0].spell = PLAIN_KILL;
            for shot in &mut k.shots {
                shot.amount = 1.;
            }
        }
        if let Some(v) = &mut plan.chakram {
            v.tick.amount = 1.;
        }
        if let Some(v) = &mut plan.storm {
            v.tick.amount = 1.;
        }
        if let Some(v) = &mut plan.volley {
            v.tick.amount = 1.;
        }
        let key = (
            plan.build.ok_or(Error::Unsupported)?,
            plan.set_reduction,
            plan.haste.to_bits(),
            plan.yards.to_bits(),
            plan.runes.as_ref().map(|r| r.crit),
        );
        let finish = plan.finish.clone();
        let runes = plan.runes.clone();
        let group = groups.entry(key).or_insert_with(|| Group {
            timeline: plan,
            candidates: vec![],
        });
        group.candidates.push(Candidate {
            index,
            damage,
            crit,
            finish,
            runes,
            total: 0.,
            stats: Accumulator::default(),
        });
    }
    let duration = fight.duration() as f64 / 1000.;
    jobs.extend(groups.into_values().map(Job::Shared));
    let scores = batch::evaluate(&jobs, workers, |job| {
        let group = match job {
            Job::Independent(index, plan) => {
                let estimate = retail_combat::trials::estimate(count, |trial| {
                    fight.dps(&mut plan.start(7).with_channel_lag(seed, trial))
                })?;
                return Ok(vec![(*index, estimate)]);
            }
            Job::Shared(group) => group,
        };
        let mut candidates = group.candidates.clone();
        let mut sink = Apply {
            end: fight.duration(),
            candidates: &mut candidates,
            unsupported: false,
            residuals: Vec::new(),
        };
        for trial in 0..count {
            sink.residuals.clear();
            sink.residuals.extend(
                sink.candidates
                    .iter()
                    .map(|c| c.finish.as_ref().and_then(|f| f.residuals(seed, trial))),
            );
            let mut actor = group.timeline.start(7).with_channel_lag(seed, trial);
            fight.run(&mut actor, &mut sink)?;
            if sink.unsupported {
                return Err(Error::Unsupported);
            }
            for (c, b) in sink.candidates.iter_mut().zip(&mut sink.residuals) {
                if let Some(dots) = b {
                    dots.drain(fight.duration() - 1, fight.duration(), |_, x| {
                        c.total += x;
                        Ok(())
                    })?;
                }
                c.stats.push(c.total / duration)?;
                c.total = 0.;
            }
        }
        candidates
            .into_iter()
            .map(|c| Ok((c.index, c.stats.finish()?)))
            .collect::<Result<Vec<_>, Error>>()
    })?;
    let mut ordered: Vec<_> = scores.into_iter().flatten().collect();
    ordered.sort_unstable_by_key(|x| x.0);
    Ok(ordered.into_iter().map(|(_, s)| s).collect())
}
