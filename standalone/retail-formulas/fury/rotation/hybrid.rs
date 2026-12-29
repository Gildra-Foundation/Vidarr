//! Native conditional Monte Carlo on the analytical Fury transition law.
//! Only the state carrying feedback into the next decision is sampled.
//! Every immediate reward (including the damage of all Lightning branches)
//! is integrated before the draw. No external simulator or saved rates.
mod adaptive;
mod berserk;
mod health;
mod gear;
pub use gear::{DpsGap, Equipment, GearCheck, GearRow, GearScreen};
mod horizon;
mod paired;
mod reuse;
mod rolling;
mod wounds;
pub use adaptive::{Precision, Refinement};
pub use horizon::{
    Assessment, Comparison, Forecast, Horizon, Pull, Ranked, Score, Screen, SlayerPoll,
    SlayerTiming, Standing,
};
pub use paired::Gain;

use super::{
    storm, Action, BerserkerRates, Branch, Failure, Fury, ItemStats, Rage, Resolution, Reward,
    State, Target, Weapon, TERMS,
};
use crate::{
    markov::{self, sample::Stream},
    Error,
};

/// Each batch starts independently, then carries all resources, charges
/// and residual Avatar time across successive manual cooldowns. Without
/// a manual cast a block ends on the first decision at or after 64 GCDs.
/// No state changes at that boundary. Rates use actual elapsed time.
#[derive(Clone, Copy, Debug)]
pub struct Budget {
    pub seed: u64,
    pub batches: usize,
    pub warmup: usize,
    pub cycles: usize,
}

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Estimate {
    pub dps: f64,
    pub odyn_dps: f64,
    pub odyn_dot_dps: f64,
    pub odyn_per_second: f64,
    pub odyn_ticks_per_second: f64,
    pub odyn_rage_per_second: f64,
    /// Closing minus opening uncredited Odyn ticks per measured second.
    pub odyn_carry_per_second: f64,
    /// Closing minus opening cooldown seconds per measured second.
    pub odyn_cooldown_carry_per_second: f64,
    /// Sampling error across independent batches, excluding model bias.
    pub standard_error: f64,
    pub wounds_standard_error: f64,
    pub execute_standard_error: f64,
    pub rampage_standard_error: f64,
    pub raging_blow_standard_error: f64,
    pub lightning_dps: f64,
    pub avatar_uptime: f64,
    pub power_procs_per_second: f64,
    pub storm_procs_per_second: f64,
    pub extensions_per_second: f64,
    pub blast_per_second: f64,
    pub clap_per_second: f64,
    pub lightning_per_second: f64,
    pub generated: f64,
    pub refunded: f64,
    pub spent: f64,
    pub wasted: f64,
    pub execute_per_second: f64,
    pub raging_blow_per_second: f64,
    pub rampage_per_second: f64,
    pub wounds_dps: f64,
    pub wounds_ticks_per_second: f64,
    pub wounds_effective_ticks_per_second: f64,
    pub wounds_uptime: f64,
    /// Closing minus opening pending tick weight, per measured second.
    pub wounds_carry_per_second: f64,
    pub recklessness_per_second: f64,
    pub recklessness_uptime: f64,
    pub berserker: BerserkerRates,
    /// Closing minus opening pending Berserk stack-seconds per measured second.
    pub berserk_carry_per_second: f64,
    /// Gross time saved by Anger Management before clipping, seconds per second.
    pub anger_reduction_per_second: f64,
    /// Unusable reduction plus the wait for the next eligible decision.
    pub anger_excess_per_second: f64,
    pub overlap: f64,
    pub activation_rage_per_second: f64,
    pub activation_waste_per_second: f64,
    pub bloodbath_dps: f64,
    pub bloodbath_per_second: f64,
    pub crushing_blow_dps: f64,
    pub crushing_blow_per_second: f64,
    pub sudden_death_per_second: f64,
    pub bloodbath_dot_standard_error: f64,
    pub bloodbath_dot_dps: f64,
    pub bloodbath_ticks_per_second: f64,
    pub bloodbath_carry_per_second: f64,
    /// Joint draws used, including warmup. Shared draws count for each recipient.
    pub steps: u64,
}

const ODYN: usize = 19;
const IMMEDIATE: usize = ODYN + 5;
const ACTIVATION: usize = IMMEDIATE + wounds::N;
const CREDIT: usize = ACTIVATION + 4;
const STACKS: usize = CREDIT + 2;
const ODYN_CARRY: usize = STACKS + berserk::N;
const COOLDOWN_CARRY: usize = ODYN_CARRY + 1;
const OUTPUTS: usize = COOLDOWN_CARRY + 1;
type Immediate = [f64; IMMEDIATE];
type Values = [f64; OUTPUTS];

fn rewards(r: &[f64; TERMS]) -> Immediate {
    let v = |index: Reward| r[index as usize];
    let damage = v(Reward::WeaponDps)
        + v(Reward::BloodthirstDps)
        + v(Reward::RagingBlowDps)
        + v(Reward::RampageDps)
        + v(Reward::WhirlwindDps)
        + v(Reward::OdynDps)
        + v(Reward::OdynDot)
        + v(Reward::ExecuteDps)
        + v(Reward::ClapDps)
        + v(Reward::BlastDps)
        + v(Reward::LightningDps)
        + v(Reward::BloodbathDps)
        + v(Reward::CrushingBlowDps);
    [
        damage,
        v(Reward::LightningDps),
        v(Reward::ExtendedAvatarTime),
        v(Reward::PowerGrants),
        v(Reward::StormProcs),
        v(Reward::Generated),
        v(Reward::Refunded),
        v(Reward::Spent),
        v(Reward::Wasted),
        v(Reward::AvatarExtensions),
        v(Reward::BlastPerSecond),
        v(Reward::ClapPerSecond),
        v(Reward::LightningPerSecond),
        v(Reward::BloodbathDps),
        v(Reward::BloodbathPerSecond),
        v(Reward::CrushingBlowDps),
        v(Reward::CrushingBlowPerSecond),
        v(Reward::SuddenDeath),
        v(Reward::ReckAvatarOverlap),
        v(Reward::OdynDps),
        v(Reward::OdynDot),
        v(Reward::OdynCasts),
        v(Reward::OdynTicks),
        v(Reward::OdynRage),
    ]
}

// The same joint outcome carries the proc, charges, timers and rage.
// Continue integrating the reward even after selecting a successor.
#[derive(Default)]
pub(super) struct Draw {
    // The chosen Bloodthirst crit also determines the next bleed clock.
    pub(super) gushing: bool,
    pub(super) consumed: bool,
    mass: f64,
    pub(super) next: Option<State>,
    expected: Immediate,
}

/// A position inside the selected conditional law. Refine the same
/// uniform number in the exact lexicographic order of the matrix edges.
pub(super) struct Ticket(f64);

impl Ticket {
    pub fn pick(&mut self, first: f64) -> usize {
        if first == 1. {
            return 0;
        }
        if first == 0. {
            return 1;
        }
        if self.0 < first {
            self.0 /= first;
            0
        } else {
            self.0 = (self.0 - first) / (1. - first);
            1
        }
    }
}

impl Draw {
    /// Only rage generation and overflow vary with the weapon outcome.
    /// Power and Sudden Death were averaged conditional on this parent.
    pub(super) fn pay(&mut self, p: f64, r: &[f64; TERMS]) {
        for (sum, x) in self.expected.iter_mut().zip(rewards(r)) {
            *sum += p * x;
        }
    }
    pub(super) fn group(&mut self, u: f64, p: f64, generated: f64, waste: f64) -> Option<Ticket> {
        if !(0. ..=1.).contains(&p) {
            self.mass = f64::NAN;
            return None;
        }
        if p == 0. {
            return None;
        }
        let lower = self.mass;
        self.mass += p;
        self.expected[5] += p * generated;
        self.expected[8] += p * waste;
        // Keep the last positive outcome in case the CDF ends a few
        // ulps below one. Check its total before accepting the draw.
        if lower <= u && (u < self.mass || self.mass >= 1. - 1e-10) {
            Some(Ticket(((u - lower) / p).min(1. - f64::EPSILON / 2.)))
        } else {
            None
        }
    }

    #[cfg(test)]
    fn add(&mut self, u: f64, next: impl FnOnce() -> State, p: f64, r: &[f64; TERMS]) {
        self.pay(p, r);
        if self.group(u, p, 0., 0.).is_some() {
            self.next = Some(next());
        }
    }

    fn finish(self) -> Result<(State, Immediate), Failure> {
        if !self.mass.is_finite()
            || (self.mass - 1.).abs() > 1e-10
            || self.expected.iter().any(|x| !x.is_finite())
        {
            return Err(markov::Error::InvalidLaw.into());
        }
        Ok((self.next.ok_or(markov::Error::InvalidLaw)?, self.expected))
    }
}

// Renewal cycles can end a fraction of a GCD beyond the nominal
// cooldown. Estimate E[damage] / E[time], retaining their covariance.
struct Groups {
    n: f64,
    total: Values,
    time: f64,
    dd: Values,
    dt: Values,
    tt: f64,
}

impl Default for Groups {
    fn default() -> Self {
        Self {
            n: 0.,
            total: [0.; OUTPUTS],
            time: 0.,
            dd: [0.; OUTPUTS],
            dt: [0.; OUTPUTS],
            tt: 0.,
        }
    }
}
impl Groups {
    fn add(&mut self, total: Values, time: f64) {
        if self.n > 0. {
            let t = time - self.time / self.n;
            let w = self.n / (self.n + 1.);
            for (i, &sample) in total.iter().enumerate() {
                let d = sample - self.total[i] / self.n;
                self.dd[i] += w * d * d;
                self.dt[i] += w * d * t;
            }
            self.tt += w * t * t;
        }
        for (sum, x) in self.total.iter_mut().zip(total) {
            *sum += x;
        }
        self.time += time;
        self.n += 1.;
    }

    fn rates(&self) -> Result<(Values, Values), Failure> {
        if self.n < 2. || self.time <= 0. || !self.time.is_finite() {
            return Err(markov::Error::NonFiniteRate.into());
        }
        let rates = self.total.map(|v| v / self.time);
        let mut se = [0.; OUTPUTS];
        for (i, &rate) in rates.iter().enumerate() {
            let residual = self.dd[i] - 2. * rate * self.dt[i] + rate * rate * self.tt;
            se[i] = (residual.max(0.) * self.n / (self.n - 1.)).sqrt() / self.time;
            if !residual.is_finite() || !se[i].is_finite() || !rate.is_finite() {
                return Err(markov::Error::NonFiniteRate.into());
            }
        }
        Ok((rates, se))
    }
}

/// Borrowed inputs for one phase. Candidates can differ in their build,
/// equipped items, weapons and phase resolution.
#[derive(Clone, Copy)]
pub struct Candidate<'a> {
    pub build: &'a Fury,
    pub race: &'a str,
    pub items: &'a [ItemStats],
    pub full_plate: bool,
    pub weapons: [&'a Weapon; 2],
    pub target: Target,
    pub resolution: Resolution,
}

/// A validated, immutable Mountain Thane phase. Reuse it across
/// independent batches and repeated estimates at different budgets.
pub struct Storm {
    key: reuse::Key,
    phases: storm::Phases,
    stacks: Option<storm::berserk::Table>,
    period: u64,
    manual: u32,
    charges: u8,
}

#[derive(Default)]
struct Path {
    wounds: wounds::Path,
    stacks: berserk::Ledger,
}

struct Step {
    next: State,
    expected: Immediate,
    ticks: u64,
    seconds: f64,
    spent: Rage,
}

impl Storm {
    fn activate(&self, mut s: State) -> Result<State, Failure> {
        if self.manual == 0 {
            return Ok(s);
        }
        let cap = self.phases.up.blast.as_ref().ok_or(Error::Entry)?[0].max_stacks;
        for _ in 0..self.charges {
            s.blast.grant(cap);
        }
        s.clap = Default::default();
        s.storm.0 = s.storm.0.checked_add(self.manual).ok_or(Error::Overflow)?;
        Ok(s)
    }

    fn draw(&self, s: State, u: f64, path: &mut Path, degree: u64) -> Result<Step, Failure> {
        let (model, expiry, storm) = self.phases.during(s, self.phases.remaining(degree));
        let mut draw = Draw::default();
        let mut adjusted = None;
        let left = storm.reck.map_or(0, |r| r.left);
        let (delta, spent) = model.visit_expiring(
            s,
            None,
            expiry,
            Some(storm),
            None,
            |action, delta| {
                let ticks = 3 * delta / model.strikes.gcd_ms;
                path.stacks
                    .advance(self, degree == 0, left > 0, action, ticks)
            },
            |action, delta, effects, frame, _| {
                if let Some(f) = frame {
                    let ticks = 3 * delta / model.strikes.gcd_ms;
                    let hit = f.hit(
                        s,
                        action,
                        model,
                        effects,
                        ticks * model.strikes.gcd_us,
                        None,
                    )?;
                    adjusted = Some((action, hit));
                }
                path.wounds.observe(
                    model,
                    s,
                    action,
                    delta,
                    effects,
                    self.phases.wounds.as_ref(),
                    left,
                    frame,
                )?;
                Ok(std::ops::ControlFlow::Continue(None))
            },
            super::Destinations::Sample(u, &mut draw),
        )?;
        let ticks = 3 * delta / model.strikes.gcd_ms;
        if !(1..=6).contains(&ticks) || ticks * model.strikes.gcd_ms != 3 * delta {
            return Err(markov::Error::InvalidLaw.into());
        }
        let (next, mut expected) = draw.finish()?;
        if let Some((action, hit)) = adjusted {
            // Replace the entire immediate reward exactly once. Keep the
            // original proc counts, resources and successor probabilities.
            // The interval's periodic reward already uses the stack
            // level at each tick. Preserve it when replacing the rest.
            expected[0] = hit.direct + hit.lightning + hit.autos + expected[ODYN + 1];
            expected[1] = hit.lightning;
            match action {
                Some(Action::OdynsFury) => expected[ODYN] = hit.direct,
                Some(Action::Bloodbath) => expected[13] = hit.direct,
                Some(Action::CrushingBlow) => expected[15] = hit.direct,
                _ => (),
            }
        }
        Ok(Step {
            next,
            expected,
            ticks,
            seconds: model.elapsed(delta) as f64 / 1e6,
            spent,
        })
    }

    fn validate(&self, budget: Budget) -> Result<(), Failure> {
        let Budget {
            seed: _,
            batches,
            warmup,
            cycles,
        } = budget;
        let rounds = warmup.checked_add(cycles).ok_or(Error::Overflow)?;
        if batches < 2
            || batches > u32::MAX as usize
            || cycles == 0
            || warmup == 0
            || self
                .period
                .checked_mul(rounds as u64)
                .is_none_or(|v| v > u32::MAX as u64)
        {
            return Err(Error::Stats.into());
        }
        Ok(())
    }

    fn batch(&self, budget: Budget, batch: usize) -> Result<(Values, f64, u64), Failure> {
        let Budget {
            seed,
            warmup,
            cycles,
            ..
        } = budget;
        let rounds = warmup + cycles;
        let mut steps = 0u64;
        let mut rng = Stream::new(seed, batch);
        let mut state = State::default();
        let mut total = [0.; OUTPUTS];
        let mut time = 0.;
        let mut path = Path::default();
        let cast = self.phases.cast();
        let accelerated = cast.and_then(|c| c.anger.map(|a| (a, c)));
        let unit = self.phases.up.strikes.gcd_us;
        let odyn = self.phases.up.odyn;
        let pending = |s: State| odyn.map_or(0, |c| c.pending(s.odyn)) as f64;
        let mut opening = 0;
        let mut ready = 0;
        let mut elapsed = 0;
        for period in 0..rounds {
            if period == warmup {
                opening = state.odyn;
                total[ODYN_CARRY] = -pending(state);
                path.wounds.start();
                path.stacks.start();
            }
            state = self.activate(state)?;
            if let Some(cast) = cast {
                let [grant, waste] = self.phases.activate(&mut state)?;
                if period >= warmup {
                    total[ACTIVATION] += 1.;
                    total[ACTIVATION + 1] += cast.duration_ms as f64 / 1000.;
                    total[ACTIVATION + 2] += grant;
                    total[ACTIVATION + 3] += waste;
                }
            }
            let mut degree = 0;
            let mut saved_us = 0;
            while degree < self.period {
                let step = self.draw(state, rng.uniform(), &mut path, degree)?;
                if period >= warmup {
                    for (s, x) in total.iter_mut().zip(step.expected) {
                        *s += x;
                    }
                    if odyn.is_some() {
                        let length = step.ticks * unit;
                        elapsed += length;
                        if step.expected[ODYN + 2] == 0. {
                            ready += length.saturating_sub(u64::from(state.odyn));
                        }
                    }
                    if cast.is_none() && odyn.is_none() {
                        time += step.seconds;
                    }
                }
                state = step.next;
                degree += step.ticks;
                steps += 1;
                // Credit advances only the manual deadline. Neither the aura
                // clock nor a bleed nor the next swing uses accelerated time.
                if let Some((anger, c)) = accelerated {
                    saved_us += anger.reduction_us(step.spent)?;
                    let elapsed = degree * unit;
                    let progress = elapsed + 3 * saved_us;
                    let deadline = 3000 * c.cooldown_ms;
                    if progress >= deadline {
                        if elapsed < 3000 * c.duration_ms {
                            return Err(markov::Error::InvalidLaw.into());
                        }
                        if period >= warmup {
                            time += elapsed as f64 / 3e6;
                            total[CREDIT] += saved_us as f64 / 1e6;
                            total[CREDIT + 1] += (progress - deadline) as f64 / 3e6;
                        }
                        break;
                    }
                }
            }
            if period >= warmup && cast.is_some() && accelerated.is_none() {
                // Use the same fractional timeline as Recklessness, both
                // bleeds and Berserk, including the final overshoot.
                time += (degree * unit) as f64 / 3e6;
            }
        }
        if let Some(c) = odyn {
            // A finite window may contain more than time/cooldown casts.
            // Verify every group in integer thirds, including the ready
            // time lost to higher-priority actions and the final GCD.
            let casts = total[ODYN + 2] as u64;
            let issued = casts * c.spell.cooldown_ms * 3000;
            if u64::from(opening) + issued + ready != elapsed + u64::from(state.odyn) {
                return Err(markov::Error::InvalidLaw.into());
            }
            total[COOLDOWN_CARRY] = (f64::from(state.odyn) - f64::from(opening)) / 3e6;
            if cast.is_none() {
                time = elapsed as f64 / 3e6;
            }
        }
        total[ODYN_CARRY] += pending(state);
        if (total[ODYN + 3] + total[ODYN_CARRY] - 4. * total[ODYN + 2]).abs() > 1e-8 {
            return Err(markov::Error::InvalidLaw.into());
        }
        total[STACKS..ODYN_CARRY].copy_from_slice(&path.stacks.totals(self)?);
        let extra = path.wounds.totals(self.phases.wounds.as_ref())?;
        total[0] += extra[3] + extra[9];
        total[IMMEDIATE..ACTIVATION].copy_from_slice(&extra);
        Ok((total, time, steps))
    }

    /// Sensitivity control only. Replace M70's immediate hand impacts
    /// with the four spell-table offsets. The first hand starts the bleed.
    /// No change to rage, Enrage, the action policy or the random stream.
    pub fn with_odyn_table_delays(mut self) -> Result<Self, Failure> {
        self.phases.apply_odyn_delays()?;
        if let Some(table) = self.stacks.as_mut() {
            table.apply_odyn_delays()?;
        }
        Ok(self)
    }

    /// Compile a shortlist in input order. The preparation pool joins
    /// before sampling starts, so the two stages share one CPU budget.
    pub fn prepare_many(
        candidates: &[Candidate<'_>],
        workers: usize,
    ) -> Result<Vec<Self>, Failure> {
        Self::thane_tables(candidates, workers, super::TableMode::Fixed)
    }

    fn thane_tables(
        candidates: &[Candidate<'_>],
        workers: usize,
        mode: super::TableMode,
    ) -> Result<Vec<Self>, Failure> {
        let limit = std::num::NonZeroUsize::new(workers).ok_or(Error::Stats)?;
        let mut models = Vec::with_capacity(candidates.len());
        markov::parallel::ordered(
            candidates.len(),
            limit,
            |i| {
                let c = candidates[i];
                c.build.thane_phase(
                    c.race,
                    c.items,
                    c.full_plate,
                    c.weapons,
                    c.target,
                    c.resolution,
                    mode,
                )
            },
            |_, model| models.push(model),
        )?;
        Ok(models)
    }

    /// The caller sets one thread limit for all candidates. Group IDs
    /// determine the streams, independently of the scheduling order.
    pub fn estimate_many(
        models: &[Self],
        budget: Budget,
        workers: usize,
    ) -> Result<Vec<Estimate>, Failure> {
        Self::reduce(models, budget, workers, |_, _| {})
    }

    /// Compare each subsequent candidate to the first on the same batch
    /// streams. Reuse its totals in the ordered reduction, without a second
    /// run or a batch-by-candidate allocation. Results follow input order.
    pub fn compare(
        models: &[Self],
        budget: Budget,
        workers: usize,
    ) -> Result<(Vec<Estimate>, Vec<Gain>), Failure> {
        if models.len() < 2 {
            return Err(Error::Stats.into());
        }
        let mut pairs: Vec<_> = (1..models.len())
            .map(|_| paired::Pairs::default())
            .collect();
        let mut baseline = (0., 0.);
        let rows = Self::reduce(models, budget, workers, |index, sample| {
            if index == 0 {
                baseline = sample;
            } else {
                pairs[index - 1].add(baseline, sample);
            }
        })?;
        let gains = pairs
            .into_iter()
            .map(|p| p.finish().ok_or(markov::Error::NonFiniteRate))
            .collect::<Result<Vec<_>, _>>()?;
        Ok((rows, gains))
    }

    fn reduce(
        models: &[Self],
        budget: Budget,
        workers: usize,
        mut pair: impl FnMut(usize, (f64, f64)),
    ) -> Result<Vec<Estimate>, Failure> {
        let workers = std::num::NonZeroUsize::new(workers).ok_or(Error::Stats)?;
        for model in models {
            model.validate(budget)?;
        }
        let laws = reuse::group(models);
        let count = laws
            .len()
            .checked_mul(budget.batches)
            .ok_or(Error::Overflow)?;
        let mut totals: Vec<_> = models.iter().map(|_| (Groups::default(), 0u64)).collect();
        markov::parallel::ordered(
            count,
            workers,
            |i| laws[i % laws.len()].model.batch(budget, i / laws.len()),
            |i, (total, time, steps)| {
                for &(index, scale) in &laws[i % laws.len()].outputs {
                    let projected = reuse::project(total, scale);
                    pair(index, (projected[0], time));
                    let (groups, sum) = &mut totals[index];
                    groups.add(projected, time);
                    *sum += steps;
                }
            },
        )?;
        totals
            .into_iter()
            .map(|(groups, steps)| Self::finish(groups, steps))
            .collect()
    }

    pub fn estimate(&self, budget: Budget, workers: usize) -> Result<Estimate, Failure> {
        let mut estimates = Self::estimate_many(std::slice::from_ref(self), budget, workers)?;
        Ok(estimates.pop().expect("single model"))
    }

    fn finish(groups: Groups, steps: u64) -> Result<Estimate, Failure> {
        let (mean, se) = groups.rates()?;
        #[rustfmt::skip]
        let [
            dps, lightning_dps, avatar_uptime, power_procs_per_second, storm_procs_per_second,
            generated, refunded, spent, wasted, extensions_per_second, blast_per_second,
            clap_per_second, lightning_per_second, bloodbath_dps, bloodbath_per_second,
            crushing_blow_dps, crushing_blow_per_second, sudden_death_per_second, overlap,
            odyn_dps, odyn_dot_dps, odyn_per_second, odyn_ticks_per_second, odyn_rage_per_second,
            execute_per_second, raging_blow_per_second, rampage_per_second, wounds_dps,
            wounds_ticks_per_second, wounds_effective_ticks_per_second, active,
            wounds_carry_per_second, elapsed, bloodbath_dot_dps, bloodbath_ticks_per_second,
            bloodbath_carry_per_second, recklessness_per_second, recklessness_uptime,
            activation_rage_per_second, activation_waste_per_second,
            anger_reduction_per_second, anger_excess_per_second,
            mean_stacks, uptime, granted_per_second, rampage_reck_per_second, berserk_carry_per_second,
            odyn_carry_per_second, odyn_cooldown_carry_per_second,
        ] = mean;
        // Use the same thirds-of-a-microsecond clock in both parts of
        // uptime. The ordinary rate denominator cancels in this ratio.
        let wounds_uptime = if elapsed > 0. { active / elapsed } else { 0. };
        if !(0. ..=1.).contains(&avatar_uptime) || !(0. ..=1.).contains(&wounds_uptime) {
            return Err(markov::Error::NonFiniteRate.into());
        }
        Ok(Estimate {
            dps,
            odyn_dps,
            odyn_dot_dps,
            odyn_per_second,
            odyn_ticks_per_second,
            odyn_rage_per_second,
            odyn_carry_per_second,
            odyn_cooldown_carry_per_second,
            standard_error: se[0],
            execute_standard_error: se[IMMEDIATE],
            raging_blow_standard_error: se[IMMEDIATE + 1],
            rampage_standard_error: se[IMMEDIATE + 2],
            wounds_standard_error: se[IMMEDIATE + 3],
            lightning_dps,
            avatar_uptime,
            power_procs_per_second,
            storm_procs_per_second,
            generated: generated + activation_rage_per_second,
            refunded,
            spent,
            wasted: wasted + activation_waste_per_second,
            recklessness_per_second,
            recklessness_uptime,
            anger_reduction_per_second,
            anger_excess_per_second,
            berserker: BerserkerRates {
                mean_stacks,
                uptime,
                granted_per_second,
                rampage_reck_per_second,
            },
            berserk_carry_per_second,
            activation_rage_per_second,
            activation_waste_per_second,
            overlap,
            bloodbath_dps,
            bloodbath_per_second,
            crushing_blow_dps,
            crushing_blow_per_second,
            sudden_death_per_second,
            bloodbath_dot_standard_error: se[IMMEDIATE + 9],
            extensions_per_second,
            blast_per_second,
            clap_per_second,
            lightning_per_second,
            execute_per_second,
            raging_blow_per_second,
            rampage_per_second,
            wounds_dps,
            wounds_ticks_per_second,
            wounds_effective_ticks_per_second,
            wounds_uptime,
            wounds_carry_per_second,
            bloodbath_dot_dps,
            bloodbath_ticks_per_second,
            bloodbath_carry_per_second,
            steps,
        })
    }
}

impl Fury {
    /// Opt-in hybrid estimate for one stationary Mountain Thane phase.
    /// Background Avatar supports manual Recklessness, both replacement
    /// attacks, their periodic damage and Deep Wounds. Manual Avatar
    /// still excludes periodic effects.
    pub fn hybrid_storm(
        &self,
        race: &str,
        items: &[ItemStats],
        full_plate: bool,
        weapons: [&Weapon; 2],
        target: Target,
        resolution: impl Into<Resolution>,
        budget: Budget,
    ) -> Result<Estimate, Failure> {
        self.prepare_hybrid_storm(race, items, full_plate, weapons, target, resolution)?
            .estimate(budget, 1)
    }

    /// Compile the shared terms once before distributing independent work.
    pub fn prepare_hybrid_storm(
        &self,
        race: &str,
        items: &[ItemStats],
        full_plate: bool,
        weapons: [&Weapon; 2],
        target: Target,
        resolution: impl Into<Resolution>,
    ) -> Result<Storm, Failure> {
        self.thane_phase(
            race,
            items,
            full_plate,
            weapons,
            target,
            resolution.into(),
            super::TableMode::Fixed,
        )
    }

    /// Cheap inventory check, before allocating stat tables. Passing
    /// does not validate item data, level, target or talent point budgets.
    pub fn check_variable_thane_talents(&self) -> Result<(), Failure> {
        self.check_variable_talents(Branch::Thane)
    }

    fn thane_talents(&self, variable: bool) -> Result<super::RotationModes, Failure> {
        let modes = self.rotation_modes(Branch::Thane);
        if variable && self.entry(117400).is_none() {
            return Err(Error::Entry.into());
        }
        let background = modes.background_storm || variable;
        let supported = |id| {
            background
                && match id {
                    // The joint law carries both timers across every cooldown.
                    136451 | 112274 => true,
                    112224 | 112267 | 112275 | 136449 | 112271 => variable,
                    // The fixed law couples manual buffs to a full pair.
                    // Variable readiness distinguishes each source of stacks.
                    117402 | 136068 | 136070 | 112281 | 112285 | 117382 | 137472 | 136735
                    | 118833 => variable,
                    // Without a manual cast there is no replacement or
                    // cooldown to reduce. Rampage still grants strength.
                    134032 | 119139 => variable,
                    137002..=137004 => variable && self.berserker_rank().is_ok(),
                    // M70 apl_warrior.cpp:96–115. Thane never casts Bladestorm
                    // or Storm Bolt here, even with both spells selected.
                    112284 | 112198 | 118850 => true,
                    // Flashing Skies only adds a bolt inside Thunder Blast
                    // (sc_warrior.cpp:4037). Without Blast this has no effect.
                    117394 => self.entry(118833).is_none(),
                    _ => false,
                }
        };
        if let Some(id) = self.rotation_blockers(modes).find(|&id| !supported(id)) {
            return Err(Failure::UnsupportedTalent(id));
        }
        for id in [112271, 118833, 117385]
            .into_iter()
            .filter(|&id| !variable || id == 117385)
            .chain(
                [112281, 119139, 136451, 137472, 112301]
                    .into_iter()
                    .filter(|_| !background),
            )
        {
            if self.entry(id).is_some() {
                return Err(Failure::UnsupportedTalent(id));
            }
        }
        Ok(modes)
    }

    fn thane_phase(
        &self,
        race: &str,
        items: &[ItemStats],
        full_plate: bool,
        weapons: [&Weapon; 2],
        target: Target,
        resolution: Resolution,
        mode: super::TableMode,
    ) -> Result<Storm, Failure> {
        let variable = mode != super::TableMode::Fixed;
        let modes = self.thane_talents(variable)?;
        let background = modes.background_storm;
        let prepare = self.model_factory_timed(
            Branch::Thane,
            race,
            items,
            full_plate,
            weapons,
            target,
            resolution,
            None,
            mode,
        )?;
        let down = prepare(false, false, 0)?;
        let has_avatar = self.entry(117402).is_some() || self.entry(112285).is_some();
        let up = (!variable || has_avatar)
            .then(|| prepare(false, true, 0))
            .transpose()?;
        let key = reuse::Key::new(
            self,
            race,
            items,
            full_plate,
            weapons,
            target,
            resolution,
            (background || variable)
                && down.execute.is_none()
                && up.as_ref().is_none_or(|m| m.execute.is_none()),
        )?;
        if background || variable {
            let proc_ms = if self.entry(117402).is_some() {
                self.storm_duration_ms()?
            } else {
                0
            };
            let timed = self
                .entry(112281)
                .map(|_| {
                    let cast = if variable {
                        self.variable_recklessness()?
                    } else {
                        self.recklessness_cooldown()?
                    };
                    Ok::<_, Failure>((prepare(true, false, 0)?, cast))
                })
                .transpose()?;
            let phases = match (up, timed) {
                (Some(up), Some((reck, cast))) => {
                    storm::Phases::timed(down, up, reck, prepare(true, true, 0)?, proc_ms, cast)?
                }
                (Some(up), None) => storm::Phases::new(down, up, proc_ms, 0)?,
                (None, timed) => storm::Phases::without_avatar(down, timed)?,
            };
            let stacks = (self.berserker_rank()? > 0)
                .then(|| {
                    if variable {
                        storm::berserk::Table::with_minimum(&phases, &prepare, 750_000)
                    } else {
                        storm::berserk::Table::new(&phases, &prepare)
                    }
                })
                .transpose()?;
            return Ok(Storm {
                key,
                stacks,
                period: phases.period().unwrap_or(64 * 3),
                phases,
                manual: 0,
                charges: 0,
            });
        }
        let up = up.ok_or(Error::Entry)?;
        let cast = self.avatar_cooldown()?;
        if cast.storm_charges == 0
            || cast.rage != super::Rage::default()
            || cast.berserk_stacks != 0
            || cast.snap_induction
            || cast.anger.is_some()
            || cast.duration_ms + 2 * cast.storm_duration_ms > cast.cooldown_ms
            || up.blast.is_none()
        {
            return Err(Error::Entry.into());
        }
        let unit = up.strikes.gcd_us;
        Ok(Storm {
            key,
            stacks: None,
            phases: storm::Phases::new(down, up, cast.storm_duration_ms, cast.blast_extension_ms)?,
            period: (3000 * cast.cooldown_ms).div_ceil(unit),
            manual: (3000 * cast.duration_ms)
                .try_into()
                .map_err(|_| Error::Overflow)?,
            charges: cast.storm_charges,
        })
    }
}

#[cfg(test)]
mod gnome;

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn grouped_successors_match_every_interval_of_the_expanded_matrix() {
        use super::super::Grid;
        use crate::armor::Armor;
        let weapon = Weapon {
            min: 300.,
            max: 420.,
            speed: 3.6,
            dps: 100.,
        };
        // Exercise both the two-way charge split and the joint timed
        // proc law, with conditional weapon bins and both rage projections.
        for extra in [
            vec![112205, 117382, 112285],
            vec![112281, 119139, 136451, 112301],
        ] {
            let ids: Vec<_> = [112261, 112265, 112277, 117400, 117402, 117404]
                .into_iter()
                .chain(extra)
                .map(|id| (id, 1))
                .collect();
            let build = Fury::new(&ids).unwrap();
            for resolution in [
                Grid::Five.into(),
                Resolution {
                    rage: Grid::Exact,
                    weapon_bins: 24,
                },
            ] {
                let model = build
                    .prepare_hybrid_storm(
                        "pandaren",
                        &[],
                        false,
                        [&weapon; 2],
                        Target {
                            health_pct: 15.,
                            armor: Armor::RAID_90,
                        },
                        resolution,
                    )
                    .unwrap();
                let mut state = State::default();
                let mut stream = Stream::new(28391, 0);
                let mut path = Path::default();
                for _ in 0..2 {
                    state = model.activate(state).unwrap();
                    model.phases.activate(&mut state).unwrap();
                    let mut degree = 0;
                    while degree < model.period {
                        let (m, expiry, window) =
                            model.phases.during(state, model.phases.remaining(degree));
                        let row = m.row_expiring(state, None, expiry, Some(window)).unwrap();
                        let mut expected = [0.; IMMEDIATE];
                        for edge in &row {
                            for (v, x) in expected.iter_mut().zip(rewards(&edge.rewards)) {
                                *v += edge.probability * x;
                            }
                        }
                        let mut lo = 0.;
                        for edge in &row {
                            let mid = lo + edge.probability / 2.;
                            if edge.probability > 1e-12 {
                                let Step { next, .. } = model
                                    .draw(state, mid, &mut Path::default(), degree)
                                    .unwrap();
                                assert!(next == edge.next);
                            }
                            lo += edge.probability;
                        }
                        let Step {
                            next,
                            expected: actual,
                            ticks,
                            spent,
                            ..
                        } = model
                            .draw(state, stream.uniform(), &mut path, degree)
                            .unwrap();
                        assert!(row
                            .iter()
                            .all(|e| e.rewards[Reward::Spent as usize] == spent.points()));
                        for (a, e) in actual.into_iter().zip(expected) {
                            assert!((a - e).abs() <= 1e-11 * e.abs().max(1.), "{a} {e}");
                        }
                        state = next;
                        degree += ticks;
                    }
                }
            }
        }
    }

    #[test]
    fn sample_keeps_the_joint_destination_but_always_pays_the_mean() {
        for (u, n) in [(0., 0), (0.749, 0), (0.75, 1), (0.875, 2), (0.999, 2)] {
            let mut draw = Draw::default();
            for (grants, p) in [(0, 0.75), (1, 0.125), (2, 0.125), (0, 0.)] {
                let mut next = State::default();
                next.power.count = grants;
                next.storm.0 = 12_000_000 * u32::from(grants);
                let mut r = [0.; TERMS];
                r[Reward::WeaponDps as usize] = 100.;
                r[Reward::LightningDps as usize] = 40. * f64::from(grants);
                r[Reward::StormProcs as usize] = f64::from(grants);
                draw.add(u, || next, p, &r);
            }
            let (next, expected) = draw.finish().unwrap();
            assert_eq!(next.power.count, n);
            assert_eq!(next.storm.0, 12_000_000 * u32::from(n));
            assert_eq!(&expected[..5], &[115., 15., 0., 0., 0.375]);
        }
    }

    #[test]
    fn only_materialize_selected_state_and_keep_roundoff_tail() {
        let r = [0.; TERMS];
        let mut draw = Draw::default();
        draw.add(0.5, || panic!("below"), 0.5, &r);
        draw.add(0.5, State::default, 0.25, &r);
        draw.add(0.5, || panic!("above"), 0.25, &r);
        draw.finish().unwrap();
        let mut draw = Draw::default();
        let u = 1. - f64::EPSILON;
        draw.add(u, State::default, 1. - 2. * f64::EPSILON, &r);
        draw.add(u, || panic!("empty"), 0., &r);
        draw.finish().unwrap();
    }

    #[test]
    fn malformed_law_is_rejected_even_after_a_destination_is_chosen() {
        for bad in [0., 0.1, 0.6, -0.5, f64::NAN] {
            let mut draw = Draw::default();
            for p in [0.5, bad] {
                draw.add(0., State::default, p, &[0.; TERMS]);
            }
            assert!(draw.finish().is_err());
        }
        let mut draw = Draw::default();
        draw.add(0., State::default, 1., &[f64::INFINITY; TERMS]);
        assert!(draw.finish().is_err());
    }

    #[test]
    fn duration_weights_and_covariance_are_preserved_across_groups() {
        let mut groups = Groups::default();
        groups.add([10.; OUTPUTS], 1.);
        assert!(groups.rates().is_err());
        groups.add([50.; OUTPUTS], 3.);
        let (rates, se) = groups.rates().unwrap();
        assert_eq!(rates, [15.; OUTPUTS]);
        assert_eq!(se, [2.5; OUTPUTS]);
        let mut fixed = Groups::default();
        for t in [1., 3., 5.] {
            fixed.add([20. * t; OUTPUTS], t);
        }
        assert_eq!(fixed.rates().unwrap(), ([20.; OUTPUTS], [0.; OUTPUTS]));
    }
}
