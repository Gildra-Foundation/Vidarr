//! Freeze the five best purchases before any sampled calculation. A single
//! actor supplies the build, race, target and precision of every comparison.
use super::paired::Errors;
use super::{
    Candidate, Comparison, Error, Failure, Gain, Horizon, ItemStats, Score, Standing, Stream,
    Weapon,
};
use crate::selection::{self, Choice};

mod many;

#[derive(Clone, Copy)]
pub struct Equipment<'a> {
    pub items: &'a [ItemStats],
    pub full_plate: bool,
    pub weapons: [&'a Weapon; 2],
}

/// Indices in output always refer to the original input. The equipped
/// actor is zero and the purchases are numbered from one, in input order.
pub struct GearScreen<'a> {
    equipped: Candidate<'a>,
    best: Vec<Choice<Candidate<'a>>>,
}

/// Challenger minus point leader, both in damage per second. The error
/// uses the same group IDs on both sides, including the equipped row.
#[derive(Clone, Copy, PartialEq, Debug)]
pub struct DpsGap {
    pub leader: usize,
    pub delta_dps: f64,
    pub standard_error: f64,
}

#[derive(Clone, Copy, PartialEq, Debug)]
pub struct GearRow {
    pub standing: Standing,
    pub score: Score,
    /// Original purchase index and paired gain relative to the preselected
    /// formula leader. Does not change the equipped-relative ranking.
    pub against_pick: Option<(usize, Gain)>,
    /// Available for a paired shortlist. Every unordered pair was specified
    /// before the common reduction. Only contrasts with the winner are kept.
    pub against_leader: Option<DpsGap>,
}

// Only the first paired gaps are retained until a potential final cut.
// Each belongs to an original local ID, regardless of either rank order.
type PilotGaps = Box<[(usize, f64, f64)]>;

pub struct GearCheck<'a> {
    finalists: Vec<(usize, Candidate<'a>)>,
    config: Comparison,
    width: f64,
    ranking: Vec<GearRow>,
    pick: Option<usize>,
    origin: u64,
    pilot: usize,
    reserved: usize,
    pilot_gaps: PilotGaps,
    // Set only between focus_final and the aligned pass. Even when every
    // finalist survives, the reserved final depth cannot change.
    focused: Option<std::num::NonZeroUsize>,
}

impl<'a> Candidate<'a> {
    /// The caller checks legality, stock and price before this step. The
    /// resolver can change only equipment. Errors index the purchase slice
    /// (zero-based). A resolver failure must never drop an option silently.
    pub fn screen_gear<T: Sync>(
        self,
        purchases: &'a [T],
        workers: usize,
        resolve: impl Fn(&'a T) -> Result<Equipment<'a>, Failure> + Sync,
    ) -> Result<GearScreen<'a>, selection::Error<Failure>> {
        self.screen_choices(purchases.len(), workers, |index| {
            let Equipment {
                items,
                full_plate,
                weapons,
            } = resolve(&purchases[index])?;
            let score = self
                .build
                .static_priority(self.race, items, full_plate, weapons)?;
            Ok((
                score,
                Candidate {
                    items,
                    full_plate,
                    weapons,
                    ..self
                },
            ))
        })
    }

    /// The streamed market has already scored its finalists. Rebind those
    /// exact scores to this actor without running another priority model.
    pub(in crate::fury) fn screen_choices(
        self,
        count: usize,
        workers: usize,
        evaluate: impl Fn(usize) -> Result<(f64, Self), Failure> + Sync,
    ) -> Result<GearScreen<'a>, selection::Error<Failure>> {
        Ok(GearScreen {
            equipped: self,
            best: selection::top_five(count, workers, evaluate)?,
        })
    }
}

impl<'a> GearScreen<'a> {
    /// Persist this iterator before verification. Even if the equipped gear
    /// is better than every purchase it cannot consume a shortlist slot.
    pub fn predictions(&self) -> impl ExactSizeIterator<Item = (usize, f64)> + '_ {
        self.best.iter().map(|r| (r.index + 1, r.priority))
    }

    /// The baseline participates in the final ranking and can win. This
    /// consumes the frozen screen so unrelated gear cannot be substituted.
    pub fn verify(self, config: Comparison, width: f64) -> Result<GearCheck<'a>, Failure> {
        self.check(config, width, None)
    }

    /// Freeze an additional reference from the formula, before any groups
    /// are evaluated. This direct comparison requires the finalists to fit
    /// together in the configured batch and will not raise that limit.
    pub fn verify_paired(self, config: Comparison, width: f64) -> Result<GearCheck<'a>, Failure> {
        let pick = self.best.first().map(|r| r.index + 1);
        self.check(config, width, pick)
    }

    fn finalists(self) -> Vec<(usize, Candidate<'a>)> {
        let mut finalists = Vec::with_capacity(self.best.len() + 1);
        finalists.push((0, self.equipped));
        finalists.extend(self.best.into_iter().map(|r| (r.index + 1, r.value)));
        finalists.sort_unstable_by_key(|r| r.0);
        finalists
    }

    fn check(
        self,
        config: Comparison,
        width: f64,
        pick: Option<usize>,
    ) -> Result<GearCheck<'a>, Failure> {
        let finalists = self.finalists();
        let ranking = evaluate(&finalists, config, width, pick)?;
        Ok(GearCheck {
            finalists,
            config,
            width,
            ranking,
            pick,
            origin: config.seed,
            pilot: config.groups,
            reserved: config.groups,
            pilot_gaps: Box::default(),
            focused: None,
        })
    }
}

fn pick_slot(
    finalists: &[(usize, Candidate<'_>)],
    pick: Option<usize>,
) -> Result<Option<usize>, Error> {
    pick.map(|id| {
        finalists
            .binary_search_by_key(&id, |x| x.0)
            .map_err(|_| Error::Stats)
    })
    .transpose()
}

fn evaluate(
    finalists: &[(usize, Candidate<'_>)],
    config: Comparison,
    width: f64,
    pick: Option<usize>,
) -> Result<Vec<GearRow>, Failure> {
    let inputs = finalists.iter().map(|r| r.1).collect::<Vec<_>>();
    let slot = pick_slot(finalists, pick)?;
    let ranked = config.rank_with_pick(&inputs, width, slot)?;
    Ok(reindex(ranked, finalists))
}

fn reindex(mut ranked: Vec<GearRow>, finalists: &[(usize, Candidate<'_>)]) -> Vec<GearRow> {
    for row in &mut ranked {
        row.standing.index = finalists[row.standing.index].0;
        if let Some(g) = &mut row.against_leader {
            g.leader = finalists[g.leader].0;
        }
        if let Some((id, _)) = &mut row.against_pick {
            *id = finalists[*id].0;
        }
    }
    ranked
}

impl Comparison {
    /// Rank every input. GearScreen uses the same estimator and ordering
    /// on the shortlist as this independent exhaustive control.
    pub fn rank(&self, inputs: &[Candidate<'_>], width: f64) -> Result<Vec<GearRow>, Failure> {
        self.rank_with_pick(inputs, width, None)
    }
    fn rank_with_pick(
        &self,
        inputs: &[Candidate<'_>],
        width: f64,
        pick: Option<usize>,
    ) -> Result<Vec<GearRow>, Failure> {
        if !width.is_finite() || width < 0. {
            return Err(Error::Stats.into());
        }
        let (scores, pairs, errors) = if let Some(slot) = pick {
            self.compare_to_pick(inputs, slot)?
        } else {
            (self.compare(inputs)?, Vec::new(), Errors::new())
        };
        Self::order_scores(&scores, &pairs, pick, width, |i| i, &errors)
    }

    fn order_scores(
        scores: &[Score],
        pairs: &[Gain],
        pick: Option<usize>,
        width: f64,
        global: impl Fn(usize) -> usize,
        errors: &Errors,
    ) -> Result<Vec<GearRow>, Failure> {
        let gains = scores[1..].iter().map(|row| row.gain).collect::<Vec<_>>();
        let standings = Horizon::standings(scores[0].dps, &gains, 1, width)?;
        let leader = standings[0].index;
        standings
            .into_iter()
            .map(|standing| {
                let score = scores[standing.index];
                let against_leader = if pick.is_some() {
                    let a = global(leader);
                    let b = global(standing.index);
                    let standard_error = if a == b {
                        0.
                    } else {
                        *errors.get(&(a.min(b), a.max(b))).ok_or(Error::Stats)?
                    };
                    Some(DpsGap {
                        leader,
                        delta_dps: score.dps - scores[leader].dps,
                        standard_error,
                    })
                } else {
                    None
                };
                Ok(GearRow {
                    standing,
                    score,
                    against_pick: pick.map(|i| (i, pairs[standing.index])),
                    against_leader,
                })
            })
            .collect()
    }
}

impl GearCheck<'_> {
    /// The complete observations from the last evaluated round. A pending
    /// focus changes only the inputs to the next round.
    pub fn ranking(&self) -> &[GearRow] {
        &self.ranking
    }
    pub fn seed(&self) -> u64 {
        self.config.seed
    }
    pub fn groups(&self) -> usize {
        self.config.groups
    }

    /// Overlap of marginal gain bands is a refinement trigger. It is not
    /// a simultaneous confidence interval or a bound on screening bias.
    pub fn is_close(&self) -> bool {
        self.ranking.iter().skip(1).any(|r| r.standing.contender)
    }

    /// With a frozen formula reference, refine when the leader changed
    /// or any challenger could match the leader on paired differences.
    /// Keep a strict tie. No multiple-comparison guarantee is implied.
    pub fn needs_refinement(&self) -> bool {
        let Some(pick) = self.pick else {
            return self.is_close();
        };
        self.ranking[0].standing.index != pick
            || self.ranking.iter().skip(1).any(|row| {
                let (_, gain) = row.against_pick.expect("paired reference");
                gain.percent + self.width * gain.standard_error_pp >= 0.
            })
    }

    /// Original fixed-reference policy. When the leader changes it uses
    /// equipped-relative bands. For a prespecified family of simultaneous
    /// comparisons see directly_close.
    pub fn unresolved(&self) -> bool {
        if self.pick == Some(self.ranking[0].standing.index) {
            self.needs_refinement()
        } else {
            self.is_close()
        }
    }

    /// Compare to the observed leader using the full predeclared family.
    /// The caller sets a simultaneous width for its number of comparisons
    /// and looks. This is a noise diagnostic, not a screening guarantee.
    pub fn directly_close(&self, simultaneous_width: f64) -> Result<bool, Failure> {
        if !simultaneous_width.is_finite() || simultaneous_width.is_sign_negative() {
            return Err(Error::Stats.into());
        }
        let mut close = false;
        for row in self.ranking.iter().skip(1) {
            let g = row.against_leader.ok_or(Error::Stats)?;
            let upper = g.delta_dps + simultaneous_width * g.standard_error;
            if !upper.is_finite() {
                return Err(Error::Stats.into());
            }
            close |= upper >= 0.;
        }
        Ok(close)
    }

    /// Always keep every finalist and the baseline. Use a larger disjoint
    /// range and replace, never pool, the previous estimates. Call after
    /// persisting ranking(). The optional policy belongs to the caller.
    pub fn confirm(self, groups: usize) -> Result<Self, Failure> {
        let workers = self.config.workers;
        self.confirm_with_workers(groups, workers)
    }

    /// The second pass may have fewer active requests. Change only the
    /// allocated workers, retaining the original finalists and stream.
    pub fn confirm_with_workers(mut self, groups: usize, workers: usize) -> Result<Self, Failure> {
        let next = self.next_round(groups, workers)?;
        self.pilot_gaps = self.initial_gaps()?;
        (self.config, self.reserved) = next;
        self.ranking = evaluate(&self.finalists, self.config, self.width, self.pick)?;
        Ok(self)
    }

    fn initial_gaps(&self) -> Result<PilotGaps, Error> {
        if self.pick.is_none() || self.groups() != self.pilot {
            return Ok(Box::default());
        }
        let leader = self.ranking.first().ok_or(Error::Stats)?.standing.index;
        self.ranking
            .iter()
            .map(|row| {
                let gap = row.against_leader.ok_or(Error::Stats)?;
                if gap.leader != leader {
                    return Err(Error::Stats);
                }
                Ok((row.standing.index, -gap.delta_dps, gap.standard_error))
            })
            .collect()
    }

    fn next_round(&self, groups: usize, workers: usize) -> Result<(Comparison, usize), Failure> {
        if self.focused.is_some() || workers == 0 || groups <= self.groups() {
            return Err(Error::Stats.into());
        }
        let seed =
            Stream::following_seed(self.origin, self.reserved, groups).ok_or(Error::Stats)?;
        let reserved = self.reserved.checked_add(groups).ok_or(Error::Overflow)?;
        Ok((
            Comparison {
                groups,
                seed,
                workers,
                ..self.config
            },
            reserved,
        ))
    }
}

#[cfg(test)]
mod gaps;
#[cfg(test)]
mod tests {
    use super::*;
    use crate::{
        armor::Armor,
        fury::{
            priority::Branch,
            rotation::{hybrid::SlayerTiming, Grid},
            Fury,
        },
    };

    pub(super) const HAND: Weapon = Weapon {
        min: 300.,
        max: 420.,
        speed: 3.6,
        dps: 100.,
    };
    pub(super) fn base(build: &Fury) -> Candidate<'_> {
        Candidate {
            build,
            race: "pandaren",
            items: &[],
            full_plate: true,
            weapons: [&HAND; 2],
            target: Armor::RAID_90.into(),
            resolution: Grid::Exact.into(),
        }
    }
    pub(super) fn config(branch: Branch) -> Comparison {
        Comparison {
            branch,
            timing: SlayerTiming::M70,
            duration_us: 25_000_000,
            seed: 57_339,
            groups: 32,
            workers: 3,
            batch_size: 2,
        }
    }
    pub(super) fn gear(row: &[ItemStats; 1]) -> Result<Equipment<'_>, Failure> {
        Ok(Equipment {
            items: row,
            full_plate: true,
            weapons: [&HAND; 2],
        })
    }

    #[test]
    fn both_branches_keep_market_indices_and_match_exhaustive_checks() {
        let options = [5., 85., 60., 45., 1., 90., 10., 70.].map(|v| {
            [ItemStats {
                strength: v,
                ..Default::default()
            }]
        });
        for (branch, hero) in [(Branch::Thane, 117400), (Branch::Slayer, 117411)] {
            let build = Fury::new(&[(112261, 1), (112265, 1), (112277, 1), (hero, 1)]).unwrap();
            let equipped = base(&build);
            let mut all = vec![equipped];
            all.extend(options.iter().map(|items| Candidate { items, ..equipped }));
            let screen = equipped.screen_gear(&options, 4, gear).unwrap();
            let predictions = screen.predictions().map(|r| r.0).collect::<Vec<_>>();
            assert_eq!(predictions, [6, 2, 8, 3, 4]);
            let cfg = config(branch);
            let mut check = screen.verify(cfg, 2.).unwrap();
            for (groups, reserved) in [(32, 0), (64, 32), (128, 96)] {
                if reserved != 0 {
                    check = check.confirm(groups).unwrap();
                }
                let seed = Stream::following_seed(cfg.seed, reserved, groups).unwrap();
                assert_eq!((check.seed(), check.groups()), (seed, groups));
                let exhaustive = Comparison {
                    groups,
                    seed,
                    workers: 1,
                    batch_size: all.len(),
                    ..cfg
                }
                .compare(&all)
                .unwrap();
                let mut ids = Vec::new();
                for r in check.ranking() {
                    let i = r.standing.index;
                    ids.push(i);
                    assert_eq!(r.score, exhaustive[i]);
                    assert_eq!(r.standing.gain_pct, r.score.gain.percent);
                }
                ids.sort();
                assert_eq!(ids, [0, 2, 3, 4, 6, 8]);
            }
        }
    }

    #[test]
    fn direct_pairs_match_a_separate_run_with_the_frozen_pick_equipped() {
        let options = [0., 85., 60., 45., 1., 90., 10., 70.].map(|v| {
            [ItemStats {
                strength: v,
                ..Default::default()
            }]
        });
        for (branch, hero) in [(Branch::Thane, 117400), (Branch::Slayer, 117411)] {
            let build = Fury::new(&[(112261, 1), (112265, 1), (112277, 1), (hero, 1)]).unwrap();
            let equipped = base(&build);
            let screen = || equipped.screen_gear(&options, 3, gear).unwrap();
            let cfg = Comparison {
                batch_size: 5,
                ..config(branch)
            };
            assert!(screen().verify_paired(config(branch), 2.).is_err());
            let mut plain = screen().verify(cfg, 2.).unwrap();
            let mut direct = screen().verify_paired(cfg, 2.).unwrap();
            for groups in [32, 64] {
                if groups != 32 {
                    plain = plain.confirm(groups).unwrap();
                    direct = direct.confirm(groups).unwrap();
                }
                let mut all = vec![
                    Candidate {
                        items: &options[5],
                        ..equipped
                    },
                    equipped,
                ];
                all.extend(options.iter().map(|items| Candidate { items, ..equipped }));
                let reference = Comparison {
                    groups,
                    seed: direct.seed(),
                    workers: 1,
                    ..cfg
                }
                .compare(&all)
                .unwrap();
                for (p, d) in plain.ranking().iter().zip(direct.ranking()) {
                    assert_eq!((p.standing, p.score), (d.standing, d.score));
                    let (id, gain) = d.against_pick.unwrap();
                    assert_eq!(id, 6);
                    assert_eq!(gain, reference[d.standing.index + 1].gain);
                }
                let leader = direct.ranking()[0].standing.index;
                let should = leader != 6
                    || direct.ranking().iter().skip(1).any(|r| {
                        let g = reference[r.standing.index + 1].gain;
                        g.percent + 2. * g.standard_error_pp >= 0.
                    });
                assert_eq!(direct.needs_refinement(), should);
            }
            let ties = [[ItemStats::default()]; 2];
            let tied = equipped
                .screen_gear(&ties, 1, gear)
                .unwrap()
                .verify_paired(cfg, 2.)
                .unwrap();
            assert!(tied.needs_refinement());
        }
    }

    #[test]
    fn paired_refinement_includes_ties_and_uses_the_error_of_the_challenger() {
        let build = Fury::new(&[(112261, 1), (112265, 1), (112277, 1), (117400, 1)]).unwrap();
        let equipped = base(&build);
        let options = [[ItemStats {
            strength: 90.,
            ..Default::default()
        }]; 2];
        let paired = |count, width| {
            equipped
                .screen_gear(&options[..count], 1, gear)
                .unwrap()
                .verify_paired(config(Branch::Thane), width)
                .unwrap()
        };
        // A tie with the equipped baseline would change the leader and
        // short-circuit the comparison. Tie two winning purchases instead.
        let tied = paired(2, 0.);
        assert_eq!(tied.ranking()[0].standing.index, 1);
        assert_eq!(tied.ranking()[1].standing.index, 2);
        let (id, gain) = tied.ranking()[1].against_pick.unwrap();
        assert_eq!((id, gain.percent), (1, 0.));
        assert!(gain.standard_error_pp.abs() < 1e-12);
        assert!(tied.needs_refinement());
        assert!(tied.unresolved());

        let clear = paired(1, 0.);
        assert_eq!(clear.ranking()[0].standing.index, 1);
        assert!(!clear.needs_refinement());
        assert!(!clear.unresolved());

        // The purchase is the only static pick. The equipped gear wins by
        // a clear margin, then ties the purchase. Retain the original
        // reference for every group even if it is no longer the winner.
        let empty = [[ItemStats::default()]];
        for (items, close) in [(&options[0], false), (&empty[0], true)] {
            let check = Candidate { items, ..equipped }
                .screen_gear(&empty, 1, gear)
                .unwrap()
                .verify_paired(config(Branch::Thane), 0.)
                .unwrap();
            assert_eq!(check.pick, Some(1));
            assert_eq!(check.ranking()[0].standing.index, 0);
            assert!(check.needs_refinement());
            assert_eq!(check.unresolved(), close);
        }
        let (_, g) = clear.ranking()[1].against_pick.unwrap();
        assert!(g.percent < 0. && g.standard_error_pp > 0.);
        // At fixed samples, moving the upper edge across zero must change
        // the decision even though the gain itself remains negative.
        let crossing = -g.percent / g.standard_error_pp;
        assert!(!paired(1, 0.9 * crossing).needs_refinement());
        assert!(paired(1, 1.1 * crossing).needs_refinement());
        assert!(paired(1, 1.1 * crossing).unresolved());
    }

    #[test]
    fn keep_all_five_purchases_even_when_equipped_wins_and_report_resolution_errors() {
        let build = Fury::new(&[(112261, 1), (112265, 1), (112277, 1), (117400, 1)]).unwrap();
        let equipped = base(&build);
        let mut options = [[ItemStats::default()]; 8];
        let cfg = config(Branch::Thane);
        let verify = || {
            equipped
                .screen_gear(&options, 1, gear)
                .unwrap()
                .verify(cfg, 2.)
                .unwrap()
        };
        let tied = verify();
        assert_eq!(
            tied.ranking()
                .iter()
                .map(|r| r.standing.index)
                .collect::<Vec<_>>(),
            [0, 1, 2, 3, 4, 5]
        );
        assert!(tied.is_close());
        assert!(tied.unresolved());
        assert!(tied.confirm(cfg.groups).is_err());
        assert!(verify().confirm(u32::MAX as usize).is_err());
        let next = 2 * cfg.groups;
        assert!(verify().confirm_with_workers(next, 0).is_err());
        let reference = verify().confirm(next).unwrap();
        for workers in [1, 2, 4] {
            let other = verify().confirm_with_workers(next, workers).unwrap();
            assert_eq!(other.config.workers, workers);
            assert_eq!(other.seed(), reference.seed());
            assert_eq!(other.ranking(), reference.ranking());
        }
        assert!(equipped
            .screen_gear(&options, 1, gear)
            .unwrap()
            .verify(cfg, f64::NAN)
            .is_err());
        let none = equipped
            .screen_gear(&options[..0], 1, gear)
            .unwrap()
            .verify(cfg, 2.)
            .unwrap();
        assert_eq!(none.ranking().len(), 1);
        assert!(!none.is_close());
        assert!(!none.unresolved());
        options[6][0].strength = -1.;
        assert!(matches!(
            equipped.screen_gear(&options, 3, gear),
            Err(selection::Error::Candidate { index: 6, .. })
        ));
    }
}
