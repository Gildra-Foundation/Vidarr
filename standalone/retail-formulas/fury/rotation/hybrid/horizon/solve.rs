mod bounded;
pub use bounded::{Comparison, Score};
mod shortlist;
use super::slayer::DirectBuff;
use super::{
    super::{paired, reuse, Gain, Stream},
    markov, Clock, Error, Failure, Health, Horizon, Reward,
};
pub use shortlist::{Ranked, Screen};
use std::{collections::BTreeMap, num::NonZeroUsize};

/// Expected counts over the window and total damage divided by time.
/// Exact mode has no sampling error. Discretization and model bias remain.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Forecast {
    /// Mean totals per window, populated only for variable-speed horizons.
    #[cfg(feature = "slayer-audit")]
    pub slayer_audit: super::audit::Audit,
    pub dps: f64,
    pub standard_error: f64,
    pub lightning_dps: f64,
    /// Variable Thane only. Direct damage excludes Lightning and Rend.
    /// Avatar seconds include extensions and background applications.
    pub clap_dps: f64,
    pub blast_dps: f64,
    pub clap_casts: f64,
    pub blast_casts: f64,
    pub avatar_casts: f64,
    pub avatar_seconds: f64,
    /// Already included in DPS. Executioner is the increase on Execute.
    pub slayer_dps: f64,
    pub reap_dps: f64,
    /// Immediate damage only. Bleeds and extra Slayer strikes keep their own totals.
    pub unhinged_dps: f64,
    pub unhinged_bt: f64,
    pub unhinged_bb: f64,
    pub unhinged_crits: f64,
    pub unhinged_rage: f64,
    pub bladestorm_dps: f64,
    /// Already included in direct Rampage damage.
    pub brutal_finish_bonus_dps: f64,
    pub bladestorm_casts: f64,
    pub bladestorm_ticks: f64,
    pub bladestorm_rage: f64,
    pub bolt_dps: f64,
    pub bolt_casts: f64,
    pub locked_seconds: f64,
    pub demise_stacks_spent: f64,
    pub overwhelmed_seconds: f64,
    pub blade_cdr_seconds: f64,
    pub gushing_dps: f64,
    pub rend_dps: f64,
    pub gushing_applications: f64,
    pub rend_applications: f64,
    pub executioner_bonus_dps: f64,
    pub slayer_hits: f64,
    pub demise_grants: f64,
    pub odyn_dps: f64,
    pub wounds_dps: f64,
    pub bloodbath_dot_dps: f64,
    pub reck_seconds: f64,
    pub racial_seconds: f64,
    pub racial_casts: f64,
    pub reck_casts: f64,
    pub execute_casts: f64,
    pub rampage_casts: f64,
    pub odyn_casts: f64,
    /// Earned during the final interval, already included in DPS.
    pub final_interval_damage: f64,
    pub decisions: f64,
    /// Number of conditional rows, including any shared with other recipients.
    pub work: u64,
}

impl Reward {
    pub(super) fn add(&mut self, r: &Self, p: f64) {
        #[cfg(feature = "slayer-audit")]
        self.audit.add(r.audit, p);
        self.damage += p * r.damage;
        self.slayer += p * r.slayer;
        self.reap += p * r.reap;
        self.unhinged += p * r.unhinged;
        self.unhinged_bt += p * r.unhinged_bt;
        self.unhinged_bb += p * r.unhinged_bb;
        self.unhinged_crits += p * r.unhinged_crits;
        self.unhinged_rage += p * r.unhinged_rage;
        self.bladestorm += p * r.bladestorm;
        self.bladestorm_casts += p * r.bladestorm_casts;
        self.bladestorm_ticks += p * r.bladestorm_ticks;
        self.bladestorm_rage += p * r.bladestorm_rage;
        self.bolt += p * r.bolt;
        self.bolt_casts += p * r.bolt_casts;
        self.locked_seconds += p * r.locked_seconds;
        self.demise_stacks_spent += p * r.demise_stacks_spent;
        self.overwhelmed_seconds += p * r.overwhelmed_seconds;
        self.blade_cdr_seconds += p * r.blade_cdr_seconds;
        self.gushing += p * r.gushing;
        self.rend += p * r.rend;
        self.gushing_applications += p * r.gushing_applications;
        self.rend_applications += p * r.rend_applications;
        self.executioner += p * r.executioner;
        self.slayer_hits += p * r.slayer_hits;
        self.demise_grants += p * r.demise_grants;
        self.lightning += p * r.lightning;
        self.clap += p * r.clap;
        self.blast += p * r.blast;
        self.claps += p * r.claps;
        self.blasts += p * r.blasts;
        self.avatars += p * r.avatars;
        self.avatar_time += p * r.avatar_time;
        self.odyn += p * r.odyn;
        self.wounds += p * r.wounds;
        self.bath += p * r.bath;
        self.reck_time += p * r.reck_time;
        self.racial_time += p * r.racial_time;
        self.racial_casts += p * r.racial_casts;
        self.casts += p * r.casts;
        self.executes += p * r.executes;
        self.rampages += p * r.rampages;
        self.odyn_casts += p * r.odyn_casts;
        self.final_damage += p * r.final_damage;
        self.final_rend += p * r.final_rend;
        self.final_blade += p * r.final_blade;
        self.brutal += p * r.brutal;
        self.final_brutal += p * r.final_brutal;
        self.final_lightning += p * r.final_lightning;
        self.decisions += p * r.decisions;
    }

    // Add each passive contribution only once. The common subtotal
    // stays identical to a separate run even for a requester without Rend.
    fn passives(mut self, enabled: bool, cyclone: f64, brutal: DirectBuff) -> Self {
        self.brutal *= brutal.extra;
        self.damage += self.brutal;
        self.final_damage += self.final_brutal * brutal.extra;
        #[cfg(feature = "slayer-audit")]
        {
            self.audit.rampage += self.brutal;
        }
        self.damage += self.bladestorm * (cyclone - 1.);
        self.final_damage += self.final_blade * (cyclone - 1.);
        self.bladestorm *= cyclone;
        if enabled {
            self.damage += self.rend;
            self.final_damage += self.final_rend;
        } else {
            self.rend = 0.;
            self.rend_applications = 0.;
            self.final_rend = 0.;
        }
        self
    }

    fn finish(self, seconds: f64, n: f64, se: f64, work: u64) -> Result<Forecast, Failure> {
        if ![
            self.damage,
            self.lightning,
            self.clap,
            self.blast,
            self.claps,
            self.blasts,
            self.avatars,
            self.avatar_time,
            self.slayer,
            self.reap,
            self.unhinged,
            self.unhinged_bt,
            self.unhinged_bb,
            self.unhinged_crits,
            self.unhinged_rage,
            self.bladestorm,
            self.brutal,
            self.bladestorm_casts,
            self.bladestorm_ticks,
            self.bladestorm_rage,
            self.bolt,
            self.bolt_casts,
            self.locked_seconds,
            self.demise_stacks_spent,
            self.overwhelmed_seconds,
            self.blade_cdr_seconds,
            self.gushing,
            self.rend,
            self.gushing_applications,
            self.rend_applications,
            self.executioner,
            self.slayer_hits,
            self.demise_grants,
            self.odyn,
            self.wounds,
            self.bath,
            self.reck_time,
            self.racial_time,
            self.racial_casts,
            self.final_damage,
            se,
        ]
        .iter()
        .all(|v| v.is_finite() && *v >= 0.)
            || self.avatar_time > seconds * n * (1. + 1e-10)
            || self.reck_time > seconds * n * (1. + 1e-10)
            || self.racial_time > seconds * n * (1. + 1e-10)
            || self.rend
                + self.gushing
                + self.slayer
                + self.reap
                + self.unhinged
                + self.bladestorm
                + self.bolt
                + self.executioner
                + self.lightning
                + self.clap
                + self.blast
                + self.odyn
                + self.wounds
                + self.bath
                > self.damage * (1. + 1e-10)
            || self.final_damage > self.damage * (1. + 1e-10)
        {
            return Err(markov::Error::InvalidLaw.into());
        }
        let time = n * seconds;
        Ok(Forecast {
            #[cfg(feature = "slayer-audit")]
            slayer_audit: self.audit.mean(n),
            dps: self.damage / time,
            standard_error: se / seconds,
            lightning_dps: self.lightning / time,
            clap_dps: self.clap / time,
            blast_dps: self.blast / time,
            clap_casts: self.claps / n,
            blast_casts: self.blasts / n,
            avatar_casts: self.avatars / n,
            avatar_seconds: self.avatar_time / n,
            slayer_dps: self.slayer / time,
            reap_dps: self.reap / time,
            unhinged_dps: self.unhinged / time,
            unhinged_bt: self.unhinged_bt / n,
            unhinged_bb: self.unhinged_bb / n,
            unhinged_crits: self.unhinged_crits / n,
            unhinged_rage: self.unhinged_rage / n,
            bladestorm_dps: self.bladestorm / time,
            brutal_finish_bonus_dps: self.brutal / time,
            bladestorm_casts: self.bladestorm_casts / n,
            bladestorm_ticks: self.bladestorm_ticks / n,
            bladestorm_rage: self.bladestorm_rage / n,
            bolt_dps: self.bolt / time,
            bolt_casts: self.bolt_casts / n,
            locked_seconds: self.locked_seconds / n,
            demise_stacks_spent: self.demise_stacks_spent / n,
            overwhelmed_seconds: self.overwhelmed_seconds / n,
            blade_cdr_seconds: self.blade_cdr_seconds / n,
            gushing_dps: self.gushing / time,
            rend_dps: self.rend / time,
            gushing_applications: self.gushing_applications / n,
            rend_applications: self.rend_applications / n,
            executioner_bonus_dps: self.executioner / time,
            slayer_hits: self.slayer_hits / n,
            demise_grants: self.demise_grants / n,
            odyn_dps: self.odyn / time,
            wounds_dps: self.wounds / time,
            bloodbath_dot_dps: self.bath / time,
            reck_seconds: self.reck_time / n,
            racial_seconds: self.racial_time / n,
            racial_casts: self.racial_casts / n,
            reck_casts: self.casts / n,
            execute_casts: self.executes / n,
            rampage_casts: self.rampages / n,
            odyn_casts: self.odyn_casts / n,
            final_interval_damage: self.final_damage / n,
            decisions: self.decisions / n,
            work,
        })
    }
}

/// The display baseline uses the longest initial confirmation prefix.
/// Each gain has a matching reference, including any independent retry.
#[derive(Debug)]
pub struct Assessment {
    pub pilot_gains: Vec<Gain>,
    /// First confirmation seed, also used by the display baseline.
    pub seed: u64,
    /// Actual confirmation seed for each estimate and its paired reference.
    pub seeds: Vec<u64>,
    pub counts: Vec<usize>,
    pub estimates: Vec<Forecast>,
    pub references: Vec<f64>,
    pub gains: Vec<Gain>,
    pub met: bool,
}

struct Results {
    estimates: Vec<Forecast>,
    references: Vec<f64>,
    gains: Vec<Gain>,
}

impl Horizon {
    /// One independent replacement for each paired gain above the
    /// requested uncertainty. The tighter planning target sizes the new
    /// draws. Never pool a failed estimate with its replacement. All
    /// retries share a new baseline, leaving the display scale untouched.
    pub fn compare_checked(
        models: &[Self],
        duration_us: u64,
        seed: u64,
        pilot: usize,
        plan: super::super::Precision,
        acceptance_pp: f64,
        workers: usize,
    ) -> Result<Assessment, Failure> {
        if !acceptance_pp.is_finite() || acceptance_pp < plan.target_se_pp {
            return Err(Error::Stats.into());
        }
        let mut result = Self::compare_adaptive(models, duration_us, seed, pilot, plan, workers)?;
        let mut indices = vec![0];
        let mut counts = vec![0];
        for (i, g) in result.gains.iter().enumerate() {
            if g.standard_error_pp > acceptance_pp && result.counts[i + 1] < plan.max_batches {
                let n = plan.size(result.counts[i + 1], g.standard_error_pp);
                counts[0] = counts[0].max(n);
                counts.push(n);
                indices.push(i + 1);
            }
        }
        if indices.len() > 1 {
            let reserved = pilot.checked_add(plan.max_batches).ok_or(Error::Overflow)?;
            let retry = Stream::following_seed(seed, reserved, counts[0]).ok_or(Error::Stats)?;
            let rows = Self::reduce(
                indices.iter().map(|&i| &models[i]),
                duration_us,
                retry,
                &counts,
                workers,
                &mut [],
            )?;
            for (j, &i) in indices.iter().enumerate().skip(1) {
                result.seeds[i] = retry;
                result.counts[i] = counts[j];
                result.references[i - 1] = rows.references[j - 1];
                result.estimates[i] = rows.estimates[j];
                result.gains[i - 1] = rows.gains[j - 1];
            }
        }
        result.met = result
            .gains
            .iter()
            .all(|g| g.standard_error_pp <= acceptance_pp);
        Ok(result)
    }

    /// Choose a separate budget for each comparison. Discard all pilot
    /// observations before estimating a single gain. A shortfall remains
    /// explicit even at the configured ceiling.
    pub fn compare_adaptive(
        models: &[Self],
        duration_us: u64,
        seed: u64,
        pilot: usize,
        goal: super::super::Precision,
        workers: usize,
    ) -> Result<Assessment, Failure> {
        if models.len() < 2 {
            return Err(Error::Stats.into());
        }
        let next = goal.confirmation_seed(seed, pilot)?;
        let (_, pilot_gains) = Self::compare(models, duration_us, seed, pilot, workers)?;
        let mut counts = vec![0];
        for g in &pilot_gains {
            let n = goal.size(pilot, g.standard_error_pp);
            counts[0] = counts[0].max(n);
            counts.push(n);
        }
        let Results {
            estimates,
            references,
            gains,
        } = Self::reduce(models.iter(), duration_us, next, &counts, workers, &mut [])?;
        let met = gains
            .iter()
            .all(|g| g.standard_error_pp <= goal.target_se_pp);
        Ok(Assessment {
            pilot_gains,
            seed: next,
            seeds: vec![next; models.len()],
            counts,
            estimates,
            references,
            gains,
            met,
        })
    }
}

struct Output {
    index: usize,
    bolts: f64,
    rend: bool,
    cyclone: f64,
    brutal: DirectBuff,
    fierce: bool,
}

struct Law<'a> {
    count: usize,
    model: &'a Horizon,
    brutal_window: u32,
    alternative: Option<&'a Horizon>,
    outputs: Vec<Output>,
}

impl Horizon {
    pub(super) fn fierce(&self) -> bool {
        self.slayer.as_ref().is_some_and(|s| s.fierce.thirds > 0)
    }

    /// Solve the forward Kolmogorov recurrence for the given discrete
    /// model. Never discard small branches or return partial estimates.
    pub fn exact(&self, duration_us: u64, limit: usize) -> Result<Forecast, Failure> {
        let clock = self.clock(duration_us)?;
        // Resolve one conditional law at a time so memory is bounded by
        // a single frontier. The state budget applies across all offsets.
        let (totals, work) = if let Some(delay) = &self.delay {
            let mut sum = Reward::default();
            let mut work = 0;
            for (ms, p) in delay.offsets() {
                let (r, count) = if let Some(v) = &self.variable {
                    v.exact(self, clock.health, ms * 1000, limit - work)?
                } else {
                    self.conditional(clock.delayed(ms)?, limit - work)?
                };
                sum.add(&r, p);
                work += count;
            }
            (sum, work)
        } else {
            if let Some(v) = &self.variable {
                v.exact(self, clock.health, v.off_us, limit)?
            } else {
                self.conditional(clock, limit)?
            }
        };
        totals
            .passives(
                true,
                self.slayer.as_ref().map_or(1., |s| s.cyclone),
                self.slayer.as_ref().map(|s| s.brutal).unwrap_or_default(),
            )
            .finish(duration_us as f64 / 1e6, 1., 0., work as u64)
    }

    fn conditional(&self, clock: Clock, limit: usize) -> Result<(Reward, usize), Failure> {
        let mut frontier = BTreeMap::new();
        for (rage, p) in self.swings {
            if p == 0. {
                continue;
            }
            let start = self.initial(rage);
            *frontier.entry(start).or_insert(0.) += p;
        }
        let mut totals = Reward {
            damage: self.opening,
            ..Reward::default()
        };
        let mut work = 0;
        let mut mass = 0.;
        let mut edges = Vec::new();
        while let Some((mut cursor, p)) = frontier.pop_first() {
            let (first, [miss, hit]) = self.begin(&mut cursor, clock)?;
            for (split, weight) in [(miss, 1. - hit.chance), (hit, hit.chance)] {
                if weight == 0. {
                    continue;
                }
                let mut cursor = cursor;
                let p = p * weight;
                if work >= limit {
                    return Err(markov::Error::TooManyStates.into());
                }
                work += 1;
                if self.has_contacts(&cursor, split) {
                    let (reward, terminal) =
                        self.contacts(cursor, clock, first, split, None, |next, q| {
                            *frontier.entry(next).or_insert(0.) += p * q
                        })?;
                    totals.add(&reward, p);
                    if terminal {
                        mass += p;
                    }
                    if frontier.len() > limit - work {
                        return Err(markov::Error::TooManyStates.into());
                    }
                    continue;
                }
                let (reward, terminal, (refreshed, consumed)) =
                    self.resolve(&mut cursor, clock, None, &mut edges, first, split)?;
                totals.add(&reward, p);
                if terminal {
                    mass += p;
                } else {
                    for edge in &edges {
                        if edge.probability == 0. {
                            continue;
                        }
                        let mut cursor = cursor;
                        if edge.rewards[super::super::Reward::Gushing as usize] > 0. {
                            cursor.bleeds[1] = refreshed;
                        }
                        if edge.rewards[super::super::Reward::SuddenDeathConsumed as usize] > 0. {
                            cursor.spin = consumed;
                        }
                        cursor.s = edge.next;
                        *frontier.entry(cursor).or_insert(0.) += p * edge.probability;
                        if frontier.len() > limit - work {
                            return Err(markov::Error::TooManyStates.into());
                        }
                    }
                }
            }
        }
        if (mass - 1.).abs() > 1e-9 {
            return Err(markov::Error::InvalidLaw.into());
        }
        Ok((totals, work))
    }

    fn sample(
        &self,
        health: Health,
        seed: u64,
        group: usize,
        brutal_window: u32,
        alternative: Option<&Horizon>,
    ) -> Result<Reward, Failure> {
        let mut rng = Stream::new(seed, group);
        if let Some(v) = &self.variable {
            return v.sample(self, health, &mut rng, brutal_window, alternative);
        }
        let mut clock = Clock {
            health,
            schedule: self.schedule,
        };
        // Initial white damage is integrated. Conditional on the opening
        // rage interval, the residual coordinate is uniform. Reuse it for
        // the delay to keep all later paired decisions aligned.
        let mut u = rng.uniform();
        let mut rage = self.swings[3].0;
        for (gain, p) in self.swings {
            if u < p {
                rage = gain;
                if let Some(delay) = &self.delay {
                    clock = clock.delayed(delay.offset((u / p).min(1.0_f64.next_down())))?;
                }
                break;
            }
            u -= p;
        }
        let mut cursor = self.initial(rage);
        let mut totals = Reward {
            damage: self.opening,
            ..Reward::default()
        };
        let mut unused = Vec::new();
        loop {
            let (row, done) = self.row(&mut cursor, clock, Some(rng.uniform()), &mut unused)?;
            totals.add(&row, 1.);
            if done {
                return Ok(totals);
            }
        }
    }

    pub(super) fn share(&self, other: &Self) -> Option<f64> {
        if self.variable.as_ref().map(|v| v.timing) != other.variable.as_ref().map(|v| v.timing)
            || self.slayer.is_some() != other.slayer.is_some()
            || self.map != other.map
            || self.schedule != other.schedule
            || self.delay != other.delay
            || self.opening != other.opening
            || self.swings != other.swings
        {
            return None;
        }
        let mut ratio: Option<f64> = None;
        let left = self.variable.iter().flat_map(|v| v.power_phases());
        let right = other.variable.iter().flat_map(|v| v.power_phases());
        if self.phases.len() != other.phases.len()
            || self.variable.as_ref().map(|v| v.projection_count())
                != other.variable.as_ref().map(|v| v.projection_count())
        {
            return None;
        }
        for (a, b) in self
            .phases
            .iter()
            .chain(left)
            .zip(other.phases.iter().chain(right))
        {
            if a.key != b.key {
                return None;
            }
            // Slayer shares only passive damage changes or neutral choices.
            let q = if self.slayer.is_some() {
                1.
            } else {
                reuse::multiplier(a, b)?
            };
            if ratio.is_some_and(|r| (r - q).abs() > 1e-12 * r) {
                return None;
            }
            ratio = Some(q);
        }
        ratio
    }

    /// Paired contrasts against candidate zero. Require a common action
    /// and transition law in every health table before sharing work.
    pub fn compare(
        models: &[Self],
        duration_us: u64,
        seed: u64,
        groups: usize,
        workers: usize,
    ) -> Result<(Vec<Forecast>, Vec<Gain>), Failure> {
        let r = Self::reduce(
            models.iter(),
            duration_us,
            seed,
            &vec![groups; models.len()],
            workers,
            &mut [],
        )?;
        Ok((r.estimates, r.gains))
    }

    fn reduce<'a>(
        models: impl ExactSizeIterator<Item = &'a Self>,
        duration_us: u64,
        seed: u64,
        counts: &[usize],
        workers: usize,
        leaders: &mut [shortlist::Leader],
    ) -> Result<Results, Failure> {
        let workers = NonZeroUsize::new(workers).ok_or(Error::Stats)?;
        if counts.is_empty()
            || counts.len() != models.len()
            || counts[0] > u32::MAX as usize
            || counts.iter().any(|&n| n < 2 || n > counts[0])
        {
            return Err(Error::Stats.into());
        }
        let routes = shortlist::routes(leaders, counts)?;
        let mut laws: Vec<Law<'_>> = Vec::new();
        let mut by_key = reuse::Representatives::default();
        for (i, model) in models.enumerate() {
            model.clock(duration_us)?;
            let rend = model.slayer.as_ref().map_or_else(
                || model.phases[0].phases.up.thunder_rend.is_some(),
                |s| s.rend(),
            );
            let cyclone = model.slayer.as_ref().map_or(1., |s| s.cyclone);
            let brutal = model.slayer.as_ref().map(|s| s.brutal).unwrap_or_default();
            let fierce = model.fierce();
            if let Some((j, q)) = by_key.find_or_insert(&model.phases[0].key, laws.len(), |j| {
                laws[j].model.share(model)
            }) {
                let law = &mut laws[j];
                law.count = law.count.max(counts[i]);
                law.brutal_window = law.brutal_window.max(brutal.thirds);
                if law.model.fierce() != fierce {
                    // Switching the representative to the Rend user also
                    // switches which direct rewards belong to the other side.
                    law.alternative = Some(if rend { law.model } else { model });
                }
                if rend && model.slayer.is_some() {
                    // Slayer can share with a recipient missing Storm of Blood.
                    // Thane already keys on Thunder Rend. Keep its original
                    // denominator for every accumulated Conductivity ratio.
                    law.model = model;
                }
                law.outputs.push(Output {
                    index: i,
                    bolts: q,
                    rend,
                    cyclone,
                    brutal,
                    fierce,
                });
                continue;
            }
            laws.push(Law {
                count: counts[i],
                model,
                brutal_window: brutal.thirds,
                alternative: None,
                outputs: vec![Output {
                    index: i,
                    bolts: 1.,
                    rend,
                    cyclone,
                    brutal,
                    fierce,
                }],
            });
        }
        // Stable sort keeps baseline first. For each range of group
        // indices only a prefix of laws is needed. Schedule those tasks
        // contiguously, without empty jobs or a group-by-candidate buffer.
        laws.sort_by_key(|l| std::cmp::Reverse(l.count));
        let mut blocks = Vec::new();
        let mut jobs = 0usize;
        let mut first = 0;
        for (i, law) in laws.iter().enumerate().rev() {
            if law.count == first {
                continue;
            }
            let width = i + 1;
            blocks.push((jobs, first, width));
            jobs = jobs
                .checked_add(
                    (law.count - first)
                        .checked_mul(width)
                        .ok_or(Error::Overflow)?,
                )
                .ok_or(Error::Overflow)?;
            first = law.count;
        }
        let locate = |job| {
            let (start, first, width) = blocks[blocks.partition_point(|&(s, _, _)| s <= job) - 1];
            (&laws[(job - start) % width], first + (job - start) / width)
        };
        let clock = Health::new(duration_us)?;
        let time = duration_us as f64 / 1e6;
        let mut rows = vec![Reward::default(); counts.len()];
        let mut variance = vec![0.; counts.len()];
        let mut pairs: Vec<_> = (1..counts.len())
            .map(|_| paired::Pairs::default())
            .collect();
        let mut base = 0.;
        let mut references = vec![0.; counts.len() - 1];
        markov::parallel::ordered(
            jobs,
            workers,
            |i| {
                let (law, group) = locate(i);
                law.model
                    .sample(clock, seed, group, law.brutal_window, law.alternative)
            },
            |i, r| {
                let (law, group) = locate(i);
                let n = group as f64;
                for &Output {
                    index,
                    bolts: q,
                    rend,
                    cyclone,
                    brutal,
                    fierce,
                } in &law.outputs
                {
                    if group >= counts[index] {
                        continue;
                    }
                    let mut sample = r;
                    if fierce != law.model.fierce() {
                        sample.damage = r.alternative.damage;
                        sample.final_damage = r.alternative.final_damage;
                        sample.unhinged = r.alternative.unhinged;
                        #[cfg(feature = "slayer-audit")]
                        {
                            sample.audit.blow = r.alternative.blow;
                            sample.audit.blood = r.alternative.blood;
                        }
                    }
                    sample = sample.passives(rend, cyclone, brutal);
                    sample.damage += sample.lightning * (q - 1.);
                    sample.lightning *= q;
                    sample.final_damage += sample.final_lightning * (q - 1.);
                    if let Some(&(list, local)) = routes.get(index) {
                        leaders[list].observe(local, sample.damage, time);
                    }
                    if index == 0 {
                        base = sample.damage;
                    } else {
                        pairs[index - 1].add((base, time), (sample.damage, time));
                        if group + 1 == counts[index] {
                            references[index - 1] = rows[0].damage / (time * (n + 1.));
                        }
                    }
                    if n > 0. {
                        let diff = sample.damage - rows[index].damage / n;
                        variance[index] += (n / (n + 1.)) * diff * diff;
                    }
                    rows[index].add(&sample, 1.);
                }
            },
        )?;
        let estimates = rows
            .into_iter()
            .zip(variance)
            .zip(counts)
            .map(|((r, v), &count)| {
                let n = count as f64;
                r.finish(time, n, (v / (n * (n - 1.))).sqrt(), r.decisions as u64)
            })
            .collect::<Result<_, _>>()?;
        let gains = pairs
            .into_iter()
            .map(|p| p.finish().ok_or(markov::Error::NonFiniteRate))
            .collect::<Result<_, _>>()?;
        Ok(Results {
            estimates,
            references,
            gains,
        })
    }
}
