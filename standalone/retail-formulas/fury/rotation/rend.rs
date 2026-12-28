//! Pandemic refreshes for Rend and Gushing Wound, Live M70. An observation on the stationary
//! action law. The immediate critical grant is already in the physical law.
//! Only the conditional distribution of the bleed clock is shared within
//! an action group. The original graph still determines all other rates.
use super::{Action, Failure, Fury, Model, Reward, State, TERMS};
use crate::{
    fury::{bloodbath::Bleed, equipped::Precombat},
    markov::{self, rates::Balance, Outcome},
    spell, Error,
};
use std::collections::{BTreeMap, HashMap};

#[derive(Clone, Copy, Debug, Default)]
pub(super) struct Rates {
    pub(super) damage: f64,
    pub(super) applications: f64,
    pub(super) effective: f64,
    pub(super) uptime: f64,
    pub(super) residual: f64,
}

// sc_warrior.cpp:2257–2270,7480. The triggered spell has no direct hit.
// sc_spell_data.inc:19490,62468–62469: flag 436, no initial tick, no
// hasted duration, no snapshot. Effect 2 adds zero target crit for Fury.
fn terms(fury: &Fury, race: &str, stats: &Precombat, dps: [f64; 2]) -> Result<Bleed, Error> {
    active_terms(fury, race, stats, dps, false, false)
}

pub(super) fn active_terms(
    fury: &Fury,
    race: &str,
    stats: &Precombat,
    dps: [f64; 2],
    recklessness: bool,
    avatar: bool,
) -> Result<Bleed, Error> {
    if fury.entry(137472).ok_or(Error::Entry)?.talent().spell != 1299025
        || !spell(388539)
            .ok_or(Error::Entry)?
            .effects()
            .any(|e| e.effect.id == 1323000 && e.raw() == 0.)
    {
        return Err(Error::Entry);
    }
    let mut bleed =
        fury.periodic_bleed((388539, 1024287), race, stats, dps, recklessness, avatar)?;
    // action.cpp:4288–4305 rounds the hasted tick interval to nearest ms.
    let ms = (bleed.period_us as f64 * stats.attack_haste / 1000.).round();
    if !(1. ..=bleed.duration_us as f64 / 1000.).contains(&ms) {
        return Err(Error::Stats);
    }
    bleed.period_us = (ms as u64) * 1000;
    Ok(bleed)
}

#[derive(Clone, Copy, Default, PartialEq, Eq, PartialOrd, Ord, Hash, Debug)]
pub(super) struct Clock {
    left: u64,
    elapsed: u64,
}

impl Clock {
    // M70 action.cpp:4603–4604 and dot.cpp:941–969. Refresh at the
    // opening impact preserves elapsed tick progress and carries at most
    // 30% of base duration. A timer ending at this boundary has paid out.
    pub(super) fn apply(self, duration: u64) -> Self {
        Self {
            left: duration + self.left.min(3 * duration / 10),
            ..self
        }
    }

    /// All periodic rewards in (0, length]. The last partial tick is
    /// valued at expiry (dot.cpp:1156–1167, action.cpp:5214–5216).
    pub(super) fn reward(
        self,
        length: u64,
        period: u64,
        value: impl Fn(u64) -> f64,
    ) -> (Self, [f64; 3]) {
        let active = self.left.min(length);
        let full = (self.elapsed + active) / period;
        let elapsed = (self.elapsed + active) % period;
        let mut damage = (1..=full)
            .map(|k| value(k * period - self.elapsed))
            .sum::<f64>();
        let mut ticks = full as f64;
        let next = if self.left <= length {
            if elapsed > 0 {
                let fraction = elapsed as f64 / period as f64;
                damage += value(active) * fraction;
                ticks += fraction;
            }
            Self::default()
        } else {
            Self {
                left: self.left - length,
                elapsed,
            }
        };
        (next, [damage, ticks, active as f64 / 1e6])
    }
}

/// Preserve conditional mean remaining time and tick progress. Keep
/// positive remaining times separate from the inactive atom. Include
/// every regular GCD offset from a fresh or capped application.
struct Grid {
    remaining: Vec<u64>,
    elapsed: Vec<u64>,
}
impl Grid {
    fn new(duration: u64, period: u64, gcd: u64) -> Self {
        let cap = 3 * duration / 10;
        let mut remaining = vec![0, 1, cap];
        for mut left in [duration, duration + cap] {
            while left > 0 {
                remaining.push(left);
                left = left.saturating_sub(gcd);
            }
        }
        remaining.sort_unstable();
        remaining.dedup();
        let elapsed = (0..=8).map(|k| (period * k / 8).min(period - 1)).collect();
        Self { remaining, elapsed }
    }

    fn interpolate(knots: &[u64], t: u64) -> [(u64, f64); 2] {
        let i = knots.partition_point(|&x| x < t);
        let high = knots[i];
        if high == t {
            return [(t, 1.), (t, 0.)];
        }
        let low = knots[i - 1];
        let right = (t - low) as f64 / (high - low) as f64;
        [(low, 1. - right), (high, right)]
    }

    fn project(&self, c: Clock) -> impl Iterator<Item = (Clock, f64)> {
        let phase = Self::interpolate(&self.elapsed, c.elapsed);
        Self::interpolate(&self.remaining, c.left)
            .into_iter()
            .flat_map(move |(left, p)| {
                phase
                    .into_iter()
                    .map(move |(elapsed, q)| (Clock { left, elapsed }, p * q))
            })
            .filter(|&(_, p)| p > 0.)
    }
}

struct Member {
    state: State,
    mass: f64,
    enrage: [(f64, u64); 4],
}
struct Group {
    action: Option<Action>,
    length: u64,
    applies: bool,
    members: Vec<Member>,
    mass: f64,
    links: BTreeMap<usize, f64>,
}

// A group receives exactly the stationary flow sum_i pi_i P_ij from the
// physical rows it contains. The clock closure approximates longer-range
// dependence on rage, weapon phase and exact cooldown values within each
// group. No unconditional proc rate is multiplied by an uptime.
#[derive(Clone, Copy, PartialEq, Eq)]
enum Source {
    Rend,
    Gushing,
}

// One entry per physical row. For Gushing Wound, a Bloodthirst
// contributes to two distinct rows, conditioned on its critical result.
// Outgoing mass must retain that same result through the resource cap.
#[derive(Clone, Copy, Default)]
struct Labels {
    by_crit: [Option<(usize, f64)>; 2],
    conditional: bool,
}

impl Labels {
    fn send(self, mass: f64, source: &mut Group) {
        for (index, p) in self.by_crit.into_iter().flatten() {
            *source.links.entry(index).or_default() += mass * p;
        }
    }
}

fn groups(
    model: &Model,
    base: &Balance<State, TERMS>,
    source: Source,
) -> Result<Vec<Group>, Failure> {
    let mut ids = HashMap::new();
    let mut result = Vec::new();
    let mut group = vec![Labels::default(); base.states.len()];
    for (i, (&s, &mass)) in base.states.iter().zip(&base.mass).enumerate() {
        if mass == 0. {
            continue;
        }
        let action = model.choose(s)?;
        let length = if action.is_some() {
            model.strikes.gcd_us
        } else {
            let row = model.row(s, None)?;
            let seconds = row.first().ok_or(markov::Error::InvalidLaw)?.seconds;
            if row.iter().any(|e| e.seconds != seconds) {
                return Err(markov::Error::InvalidLaw.into());
            }
            (seconds * 1e6).round() as u64
        };
        let effects = model.effects(s, action, None)?;
        let conditional = source == Source::Gushing && action == Some(Action::Bloodthirst);
        group[i].conditional = conditional;
        for crit in 0..=usize::from(conditional) {
            let accept = |e: &super::Effect| !conditional || usize::from(e.blood_crit) == crit;
            let share = if conditional {
                effects
                    .iter()
                    .filter(|e| accept(e))
                    .map(|e| e.probability)
                    .sum()
            } else {
                1.
            };
            if share == 0. {
                continue;
            }
            let mass = mass * share;
            // Whirlwind applies once on the first MH hit. The Thunder spells
            // require Crashing Thunder (sc_warrior.cpp:4063,4188,6537).
            let applies = match (source, action) {
                (Source::Gushing, _) => crit == 1,
                (_, Some(Action::Whirlwind)) => model.whirlwind[0].applies_rend,
                (_, Some(Action::ThunderClap)) => {
                    model.clap.as_ref().ok_or(Error::Entry)?[0].applies_rend
                }
                (_, Some(Action::ThunderBlast)) => {
                    model.blast.as_ref().ok_or(Error::Entry)?[0].applies_rend
                }
                _ => false,
            };
            let key = (
                action,
                applies,
                length,
                // Remaining Enrage time is correlated with Gushing's age.
                // Two Enrages lasting this whole decision may disagree
                // at the next tick, even when the action is identical.
                if source == Source::Gushing {
                    s.enrage
                } else {
                    s.enrage.min(1)
                },
                s.enrage >= length,
                s.rage >= model.cost,
                // Keep the entire cooldown for Gushing. A ready flag would
                // mix one and two GCDs remaining, permitting a refresh
                // after just two actions even without a Power reset.
                // Burst of Power spends a charge to reset that cooldown.
                if source == Source::Gushing {
                    (s.bt, s.power.count)
                } else {
                    (s.bt.min(1), 0)
                },
                s.debt <= model.strikes.ready_debt,
                s.clap.ready(),
                s.blast.count,
                s.execute == 0,
            );
            let k = *ids.entry(key).or_insert_with(|| {
                result.push(Group {
                    action,
                    length,
                    applies,
                    members: Vec::new(),
                    mass: 0.,
                    links: BTreeMap::new(),
                });
                result.len() - 1
            });
            group[i].by_crit[crit] = Some((k, share));
            let g = &mut result[k];
            g.mass += mass;
            g.members.push(Member {
                state: s,
                mass,
                enrage: effects.map(|e| {
                    (
                        if accept(&e) {
                            e.probability / share
                        } else {
                            0.
                        },
                        e.enrage,
                    )
                }),
            });
        }
    }
    for &(i, j, p) in &base.edges {
        let labels = group[i as usize];
        if !labels.conditional {
            if let Some((a, _)) = labels.by_crit[0] {
                group[j as usize].send(base.mass[i as usize] * p, &mut result[a]);
            }
        }
    }
    // Only the critical rows need the unmerged edge law. Collapsed
    // destinations can receive both outcomes at the rage cap.
    if source == Source::Gushing {
        let index: HashMap<_, _> = base.states.iter().copied().zip(&group).collect();
        for (i, labels) in group.iter().enumerate().filter(|(_, l)| l.conditional) {
            for e in model.row(base.states[i], None)? {
                if e.probability == 0. {
                    continue;
                }
                let crit = usize::from(e.rewards[Reward::Gushing as usize] > 0.);
                let (a, _) = labels.by_crit[crit].ok_or(Error::Entry)?;
                index
                    .get(&e.next)
                    .ok_or(markov::Error::InvalidLaw)?
                    .send(base.mass[i] * e.probability, &mut result[a]);
            }
        }
    }
    for g in &mut result {
        let total: f64 = g.links.values().sum();
        if total <= 0. || (total - g.mass).abs() > 1e-12 {
            return Err(markov::Error::InvalidLaw.into());
        }
        for p in g.links.values_mut() {
            *p /= total;
        }
    }
    Ok(result)
}

fn solve(
    groups: &[Group],
    source: Source,
    bleed: Bleed,
    gcd: u64,
    value: impl Fn(&Group, u64) -> f64,
) -> Result<Rates, markov::Error> {
    let grid = Grid::new(bleed.duration_us, bleed.period_us, gcd);
    let start = (0usize, Clock::default(), 0u64);
    let law = markov::rates::balance_hashed(start, |(i, clock, horizon)| {
        let g = &groups[i];
        // Bloodthirst can start Enrage and a new Gushing Wound together.
        // The second tick coincides with Enrage expiry at four seconds.
        // Expiry was registered first (buff.cpp:2497, dot.cpp:1145,
        // event_manager.cpp:145-149). Projecting the phase even with
        // exact mean can move mass across that discontinuity. Keep the
        // first duration exact, including pauses and any early refresh.
        // A refresh preserves the phase and never restarts this horizon.
        let horizon = if source == Source::Gushing && g.applies && clock.left == 0 {
            bleed.duration_us
        } else {
            horizon
        }
        .saturating_sub(g.length);
        let clock = if g.applies {
            clock.apply(bleed.duration_us)
        } else {
            clock
        };
        let (next, rewards) = clock.reward(g.length, bleed.period_us, |t| value(g, t));
        let mut row = Vec::new();
        let mut push = |c, p| {
            for (&j, &q) in &g.links {
                row.push(Outcome {
                    next: (j, c, horizon),
                    probability: p * q,
                    seconds: g.length as f64 / 1e6,
                    rewards,
                });
            }
        };
        if horizon > 0 {
            push(next, 1.);
        } else {
            for (c, p) in grid.project(next) {
                push(c, p);
            }
        }
        Ok::<_, markov::Error>(row)
    })?;
    let mut marginal = vec![0.; groups.len()];
    for (&(i, _, _), &p) in law.states.iter().zip(&law.mass) {
        marginal[i] += p;
    }
    let difference = groups
        .iter()
        .zip(marginal)
        .map(|(g, p)| (p - g.mass).abs())
        .sum::<f64>();
    let [damage, effective, uptime] = law.rates.per_second;
    // At stationarity the carried tick progress cancels exactly, including
    // partial ticks and projected transitions. Check the original marginal.
    if difference > 1e-8
        || !(0. ..=1. + 1e-9).contains(&uptime)
        || (effective * (bleed.period_us as f64 / 1e6) - uptime).abs() > 1e-8
    {
        return Err(markov::Error::InvalidLaw);
    }
    Ok(Rates {
        applications: groups
            .iter()
            .filter(|g| g.applies)
            .map(|g| g.mass)
            .sum::<f64>()
            / law.mean_seconds,
        damage,
        effective,
        uptime,
        residual: law.rates.residual,
    })
}

pub(super) fn measure(
    fury: &Fury,
    model: &Model,
    base: &Balance<State, TERMS>,
    race: &str,
    stats: &Precombat,
    dps: [f64; 2],
) -> Result<Rates, Failure> {
    if fury.entry(137472).is_none() {
        return Ok(Rates::default());
    }
    if model.recklessness || model.avatar || model.ww_delay[0] != 0 {
        return Err(Error::Entry.into());
    }
    let rate = |key: Reward| base.rates.per_second[key as usize];
    let mut applications = rate(Reward::WhirlwindPerSecond);
    if model
        .clap
        .as_ref()
        .is_some_and(|spells| spells[0].applies_rend)
    {
        applications += rate(Reward::ClapPerSecond);
    }
    if model
        .blast
        .as_ref()
        .is_some_and(|spells| spells[0].applies_rend)
    {
        applications += rate(Reward::BlastPerSecond);
    }
    if applications == 0. {
        return Ok(Rates::default());
    }
    let groups = groups(model, base, Source::Rend)?;
    let bleed = terms(fury, race, stats, dps)?;
    let result = solve(
        &groups,
        Source::Rend,
        bleed,
        model.strikes.gcd_us,
        |g, t| {
            g.members
                .iter()
                .map(|m| {
                    let amount: f64 = m
                        .enrage
                        .iter()
                        .map(|&(p, end)| p * bleed.damage[usize::from(end > t)])
                        .sum();
                    amount * m.mass * model.periodic_factor(m.state, g.action, t)
                })
                .sum::<f64>()
                / g.mass
        },
    )?;
    if (result.applications - applications).abs() > 1e-9 {
        return Err(markov::Error::InvalidLaw.into());
    }
    Ok(result)
}

pub(super) fn gushing(model: &Model, base: &Balance<State, TERMS>) -> Result<Rates, Failure> {
    let Some(cold) = model.cold else {
        return Ok(Rates::default());
    };
    let rate = |reward: Reward| base.rates.per_second[reward as usize];
    let applications = rate(Reward::Gushing);
    if model.avatar
        || model.recklessness
        || model.replaced
        || (applications - rate(Reward::BloodthirstPerSecond) * model.strikes.bt_crit).abs() > 1e-9
    {
        return Err(markov::Error::InvalidLaw.into());
    }
    if applications == 0. {
        return Ok(Rates::default());
    }
    let groups = groups(model, base, Source::Gushing)?;
    // Every application also refreshes Bloodborne, so the modifier is
    // already included in cold.bleed. It outlasts even a capped refresh.
    let result = solve(
        &groups,
        Source::Gushing,
        cold.bleed,
        model.strikes.gcd_us,
        |g, t| {
            g.members
                .iter()
                .map(|m| {
                    let amount: f64 = m
                        .enrage
                        .iter()
                        .map(|&(p, end)| p * cold.bleed.damage[usize::from(end > t)])
                        .sum();
                    amount * m.mass
                })
                .sum::<f64>()
                / g.mass
        },
    )?;
    if (result.applications - applications).abs() > 1e-9 {
        return Err(markov::Error::InvalidLaw.into());
    }
    Ok(result)
}

#[cfg(test)]
mod tests {
    use super::*;
    const SEC: u64 = 1_000_000;
    fn close(a: f64, b: f64) {
        assert!((a - b).abs() <= 1e-9 * b.abs().max(1.), "{a} vs {b}");
    }

    #[test]
    fn rend_hastes_the_interval_only_and_uses_tick_stats_without_armor() {
        let f = Fury::new(&[(137472, 1)]).unwrap();
        let mut stats = f.precombat("pandaren", &[], false).unwrap();
        stats.strength = 1000.;
        stats.crit = 0.25;
        stats.mastery_points = 10.;
        stats.attack_haste = 0.8002;
        stats.damage_versatility = 0.1;
        let result = terms(&f, "pandaren", &stats, [100.15, 110.]).unwrap();
        assert_eq!(
            (result.duration_us, result.period_us),
            (15 * SEC, 2_401_000)
        );
        let base = 1600. * 0.380931 * 1.22 * 1.25 * 1.1;
        close(result.damage[0], base);
        close(result.damage[1], base * 1.14);
        stats.attack_haste = 1.;
        let normal = terms(&f, "pandaren", &stats, [100.15, 210.]).unwrap();
        assert_eq!(normal.period_us, 3 * SEC);
        assert_eq!(normal.damage, result.damage);
        stats.attack_haste = f64::NAN;
        assert_eq!(terms(&f, "pandaren", &stats, [100.; 2]), Err(Error::Stats));
    }

    #[test]
    fn capped_and_late_refreshes_retain_tick_progress() {
        let fresh = Clock::default().apply(15 * SEC);
        let (early, before) = fresh.reward(SEC, 3 * SEC, |_| 1.);
        assert_eq!(before, [0., 0., 1.]);
        let early = early.apply(15 * SEC);
        assert_eq!(early.left, 19_500_000);
        let (late, paid) = early.reward(17 * SEC, 3 * SEC, |_| 1.);
        assert_eq!(paid, [6., 6., 17.]);
        assert_eq!(late.apply(15 * SEC).left, 17_500_000);
        let (off, paid) = early.reward(22 * SEC, 3 * SEC, |t| {
            if t == 2 * SEC {
                2.
            } else if t == 19_500_000 {
                6.
            } else {
                1.
            }
        });
        // Six full ticks, first doubled, then 2.5/3 of the final tick.
        assert_eq!(off, Clock::default());
        close(paid[0], 12.);
        close(paid[1], 6. + 2.5 / 3.);
        close(paid[2], 19.5);
    }

    #[test]
    fn interpolation_keeps_both_moments_and_does_not_invent_expiry() {
        let grid = Grid::new(15 * SEC, 2_401_000, 1_200_301);
        for c in [
            Clock::default(),
            Clock {
                left: 55,
                elapsed: 2_400_999,
            },
            Clock {
                left: 17_120_300,
                elapsed: 333_303,
            },
        ] {
            let mut means = [0.; 3];
            for (to, p) in grid.project(c) {
                assert_eq!(to.left == 0, c.left == 0);
                means[0] += p;
                means[1] += p * to.left as f64;
                means[2] += p * to.elapsed as f64;
            }
            close(means[0], 1.);
            close(means[1], c.left as f64);
            close(means[2], c.elapsed as f64);
        }
    }

    #[test]
    fn stationary_rewards_include_refreshes_and_condition_on_tick_row() {
        let gcd = 3 * SEC / 2;
        let row = |length, applies, dest| Group {
            action: None,
            length,
            applies,
            members: Vec::new(),
            mass: 1. / 3.,
            links: BTreeMap::from([(dest, 1.)]),
        };
        let rates = solve(
            &[
                row(gcd, true, 1),
                row(gcd, true, 2),
                row(15 * gcd, false, 0),
            ],
            Source::Rend,
            Bleed {
                duration_us: 15 * SEC,
                period_us: 3 * SEC,
                damage: [1., 2.],
            },
            gcd,
            |g, _| if g.applies { 2. } else { 1. },
        )
        .unwrap();
        // D + 30% carry from the second application. The tick on the
        // right boundary of that row sees its doubled reward exactly once.
        close(rates.applications * 25.5, 2.);
        close(rates.uptime * 25.5, 21.);
        close(rates.effective * 25.5, 7.);
        close(rates.damage * 25.5, 8.);
        assert!(rates.residual < 1e-10);
    }

    #[test]
    fn fresh_gushing_and_enrage_expire_on_exact_boundaries() {
        // A crit grants a fresh bleed. Condition on the outcome where
        // Bloodthirst grants Enrage. Neither a pause nor an early bleed
        // refresh changes the time of the second tick. A one-microsecond
        // extension should move just that tick into the buff.
        for gcd in [1_222_222u64, 1_184_919] {
            for gap in [gcd, gcd / 3] {
                for refresh in [false, true] {
                    let lengths = [gcd, gap, gcd, gcd, 9 * SEC];
                    let total = lengths.iter().sum::<u64>() as f64 / SEC as f64;
                    let mut groups = Vec::new();
                    let mut offset = 0;
                    for (i, length) in lengths.into_iter().enumerate() {
                        let applies = i == 0 || (refresh && i == 2);
                        let mass = 1. / lengths.len() as f64;
                        let mut enrage = [(0., 0); 4];
                        enrage[0] = (1., (4 * SEC).saturating_sub(offset));
                        groups.push(Group {
                            action: applies.then_some(Action::Bloodthirst),
                            length,
                            applies,
                            members: vec![Member {
                                state: State::default(),
                                mass,
                                enrage,
                            }],
                            mass,
                            links: BTreeMap::from([((i + 1) % lengths.len(), 1.)]),
                        });
                        offset += length;
                    }
                    for (extension, expected) in [(0, 1.), (1, 2.)] {
                        let rates = solve(
                            &groups,
                            Source::Gushing,
                            Bleed {
                                duration_us: 6 * SEC,
                                period_us: 2 * SEC,
                                damage: [0., 1.],
                            },
                            gcd,
                            |g, t| f64::from(g.members[0].enrage[0].1 + extension > t),
                        )
                        .unwrap();
                        close(rates.damage * total, expected);
                        close(rates.applications * total, if refresh { 2. } else { 1. });
                        close(rates.effective * 2., rates.uptime);
                    }
                }
            }
        }
    }

    #[test]
    fn geometric_refresh_runs_preserve_expected_active_time() {
        let gcd = 3 * SEC / 2;
        for p in [0.1, 0.5, 0.95] {
            let q = 1. - p;
            let cast = Group {
                action: Some(Action::Whirlwind),
                length: gcd,
                applies: true,
                members: Vec::new(),
                mass: 1. / (1. + q),
                links: BTreeMap::from([(0, p), (1, q)]),
            };
            let gap = Group {
                action: None,
                length: 25 * SEC,
                applies: false,
                members: Vec::new(),
                mass: q / (1. + q),
                links: BTreeMap::from([(0, 1.)]),
            };
            let rates = solve(
                &[cast, gap],
                Source::Rend,
                Bleed {
                    duration_us: 15 * SEC,
                    period_us: 3 * SEC,
                    damage: [1., 1.],
                },
                gcd,
                |_, _| 1.,
            )
            .unwrap();
            // The final cast carries 4.5s exactly if a previous cast
            // preceded it in the same run (probability p).
            let length = 1.5 / q + 25.;
            close(rates.applications * length, 1. / q);
            close(rates.uptime * length, 1.5 * p / q + 15. + 4.5 * p);
            close(3. * rates.damage, rates.uptime);
        }
    }
}
