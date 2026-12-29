//! Multiple frozen shortlists for a single actor. Group samples never
//! leave the reducer. Only unique stat vectors and requested contrasts do.
use super::super::paired::{Differences, Prefix};
use super::{reindex, Candidate, Comparison, Error, Failure, GearCheck, GearScreen, Weapon};
use std::cmp::Reverse;
use std::collections::{BTreeMap, BTreeSet};

fn vector(base: Candidate<'_>, row: Candidate<'_>) -> Result<[u64; 7], Failure> {
    let [item] = row.items else {
        return Err(Error::Stats.into());
    };
    let hands = |w: &Weapon| [w.min, w.max, w.speed, w.dps].map(f64::to_bits);
    let target = |c: Candidate<'_>| {
        [
            c.target.armor.effective_armor,
            c.target.armor.attacker_constant,
            c.target.health_pct,
        ]
        .map(f64::to_bits)
    };
    let same_build = std::ptr::eq(row.build, base.build)
        || (row.build.level() == base.build.level()
            && row.build.0.len() == base.build.0.len()
            && row.build.0.iter().all(|talent| {
                base.build
                    .entry(talent.talent().entry)
                    .is_some_and(|t| t.rank() == talent.rank())
            }));
    if !same_build
        || row.race != base.race
        || !row.full_plate
        || row.weapons.map(hands) != base.weapons.map(hands)
        || target(row) != target(base)
        || row.resolution.rage != base.resolution.rage
        || row.resolution.weapon_bins != base.resolution.weapon_bins
    {
        return Err(Error::Stats.into());
    }
    let [c, h, m, v] = item.ratings;
    Ok([item.strength, item.armor, item.bonus_armor, c, h, m, v].map(f64::to_bits))
}

fn plate_keys<'a>(
    base: Candidate<'a>,
    rows: impl Iterator<Item = Candidate<'a>>,
) -> Result<Vec<[u64; 7]>, Failure> {
    let equipped = vector(base, base)?;
    let mut keys = Vec::new();
    for row in rows {
        let key = vector(base, row)?;
        if key != equipped {
            keys.push(key);
        }
    }
    Ok(keys)
}

impl<'a> GearScreen<'a> {
    /// Exact alternatives for partitioning lists of the same actor only.
    /// The common baseline costs one evaluation per batch. A purchase
    /// matching it still keeps its original ID during verification.
    pub fn plate_keys(&self) -> Result<Vec<[u64; 7]>, Failure> {
        plate_keys(self.equipped, self.best.iter().map(|r| r.value))
    }

    /// Verify several frozen plate shortlists in a single reduction. Each
    /// candidate must have one aggregate stat row and the same actor, weapons
    /// and target. The caller must persist each list before this call.
    /// The result preserves input order and local purchase IDs. The count
    /// includes equipped. Each list and the union must fit the batch limit.
    pub fn verify_many(
        screens: Vec<Self>,
        config: Comparison,
        width: f64,
    ) -> Result<(Vec<GearCheck<'a>>, usize), Failure> {
        let base = screens.first().ok_or(Error::Stats)?.equipped;
        let round = Round {
            config,
            width,
            origin: config.seed,
            pilot: config.groups,
            prior: 0,
        };
        round
            .evaluate(
                base,
                screens.into_iter().map(|screen| {
                    let pick = screen.best.first().map(|r| r.index + 1);
                    (screen.finalists(), pick, config.groups)
                }),
            )
            .map(|(checks, unique, _)| (checks, unique))
    }
}

impl<'a> GearCheck<'a> {
    /// Original local IDs of the candidates to carry forward, including
    /// equipped. After focus_final this can be shorter than ranking().
    pub fn finalist_indices(&self) -> impl ExactSizeIterator<Item = usize> + '_ {
        self.finalists.iter().map(|row| row.0)
    }

    /// Partition pending confirmations using exactly the retained candidates.
    /// The keys have the same scope as GearScreen's.
    pub fn plate_keys(&self) -> Result<Vec<[u64; 7]>, Failure> {
        let (base, rows) = self.finalists.split_first().ok_or(Error::Stats)?;
        plate_keys(base.1, rows.iter().map(|r| r.1))
    }

    /// Confirm persisted shortlists with one fresh, larger group range.
    /// The original leaders (including no leader) and local IDs stay fixed.
    /// Only the previous worker grants may differ between the comparisons.
    /// As for verify_many, equipped is included in the unique count.
    pub fn confirm_many(
        checks: Vec<Self>,
        groups: usize,
        workers: usize,
    ) -> Result<(Vec<Self>, usize), Failure> {
        Self::confirm_prefixes(checks.into_iter().map(|c| (c, groups)).collect(), workers)
            .map(|(checks, unique, _)| (checks, unique))
    }

    /// Check all original finalists on one or two predeclared lengths.
    /// Each length has its own equipped baseline, gains and paired errors.
    /// Shared inputs are prepared once and use a common fresh group range.
    /// Returns checks in input order, distinct inputs including equipped,
    /// and the sum of maximum requested groups per distinct input.
    pub fn confirm_prefixes(
        checks: Vec<(Self, usize)>,
        workers: usize,
    ) -> Result<(Vec<Self>, usize, usize), Failure> {
        let first = &checks.first().ok_or(Error::Stats)?.0;
        if checks.iter().any(|(c, groups)| {
            c.focused.is_some()
                || *groups <= c.groups()
                || !c.compatible(first)
                || c.reserved != first.reserved
                || c.config.seed != first.config.seed
                || c.config.groups != first.config.groups
        }) {
            return Err(Error::Stats.into());
        }
        let base = first.finalists.first().ok_or(Error::Stats)?.1;
        let longest = checks.iter().map(|p| p.1).max().ok_or(Error::Stats)?;
        let (config, _) = first.next_round(longest, workers)?;
        let round = Round {
            config,
            width: first.width,
            origin: first.origin,
            pilot: first.pilot,
            prior: first.reserved,
        };
        // The first pairs may protect candidates from elimination, but
        // never contribute to a later score or its standard error.
        let gaps = checks
            .iter()
            .map(|(c, _)| c.initial_gaps())
            .collect::<Result<Vec<_>, _>>()?;
        let (mut refined, unique, work) = round.evaluate(
            base,
            checks.into_iter().map(|(c, n)| (c.finalists, c.pick, n)),
        )?;
        for (c, pilot) in refined.iter_mut().zip(gaps) {
            c.pilot_gaps = pilot;
        }
        Ok((refined, unique, work))
    }

    fn compatible(&self, first: &Self) -> bool {
        self.origin == first.origin
            && self.pilot == first.pilot
            && self.width.to_bits() == first.width.to_bits()
            && self.config.branch == first.config.branch
            && self.config.timing == first.config.timing
            && self.config.duration_us == first.config.duration_us
            && self.config.batch_size == first.config.batch_size
    }

    // n is validated by Plan or aligned_round before any multiplication.
    fn refined_at(&self, n: usize) -> bool {
        (self.groups() == 2 * n || self.groups() == 4 * n)
            && self.reserved == n + self.groups()
            && Some(self.seed()) == super::Stream::following_seed(self.origin, n, self.groups())
    }

    /// Optional final-pass elimination, once the caller has persisted the
    /// full paired refinement. Keep equipped, the original formula reference,
    /// both leaders and all challengers close to either round's leader.
    /// Persist finalist_indices() before confirm_aligned. The previous
    /// ranking remains intact, including every reason for elimination.
    pub fn focus_final(mut self, plan: crate::selection::rounds::Plan) -> Result<Self, Failure> {
        let n = plan.initial();
        let groups = plan.final_groups().ok_or(Error::Stats)?;
        self.aligned_round(n, groups, self.config.workers)?;
        if self.focused.is_some() || !self.refined_at(n) {
            return Err(Error::Stats.into());
        }
        let pick = self.pick.ok_or(Error::Stats)?;
        let (first, rest) = self.ranking.split_first().ok_or(Error::Stats)?;
        let leader = first.standing.index;
        let mut close = Vec::with_capacity(rest.len());
        for row in rest {
            let gap = row.against_leader.ok_or(Error::Stats)?;
            if gap.leader != leader {
                return Err(Error::Stats.into());
            }
            if plan
                .keep_for_final(-gap.delta_dps, gap.standard_error)
                .map_err(|_| Error::Stats)?
            {
                close.push(row.standing.index);
            }
        }
        // A mandatory anchor is not by itself a reason to run another pass.
        if close.is_empty() {
            return Err(Error::Stats.into());
        }
        // Only a close refinement triggers the final. Once required,
        // exclude a challenger only if BOTH full passes separated it.
        // The pilot leader has zero lead and zero error against itself.
        if self.pilot_gaps.len() != self.ranking.len() {
            return Err(Error::Stats.into());
        }
        for (id, lead, se) in std::mem::take(&mut self.pilot_gaps).into_vec() {
            if plan.keep_for_final(lead, se).map_err(|_| Error::Stats)? {
                close.push(id);
            }
        }
        self.finalists
            .retain(|&(id, _)| id == 0 || id == pick || id == leader || close.contains(&id));
        self.focused = std::num::NonZeroUsize::new(groups);
        Ok(self)
    }

    /// Final pass after a pilot of n groups and a confirmation of 2n or
    /// 4n groups. Every list starts at 5n even when evaluated on its own.
    /// The unused suffix of a shorter confirmation is never sampled here.
    /// As in confirm_prefixes, return local checks, unique vectors and work.
    pub fn confirm_aligned(
        checks: Vec<Self>,
        initial_groups: usize,
        groups: usize,
        workers: usize,
    ) -> Result<(Vec<Self>, usize, usize), Failure> {
        let first = checks.first().ok_or(Error::Stats)?;
        let base = first.finalists.first().ok_or(Error::Stats)?.1;
        let round = first.aligned_round(initial_groups, groups, workers)?;
        if checks.iter().any(|c| {
            !c.compatible(first)
                || !c.refined_at(initial_groups)
                || c.focused.is_some_and(|depth| depth.get() != groups)
        }) {
            return Err(Error::Stats.into());
        }
        round.evaluate(
            base,
            checks.into_iter().map(|c| (c.finalists, c.pick, groups)),
        )
    }

    fn aligned_round(&self, n: usize, groups: usize, workers: usize) -> Result<Round, Failure> {
        let prior = n.checked_mul(5).ok_or(Error::Overflow)?;
        let end = prior.checked_add(groups).ok_or(Error::Overflow)?;
        if n < 2 || n != self.pilot || groups <= 4 * n || workers == 0 || end > u32::MAX as usize {
            return Err(Error::Stats.into());
        }
        let seed = super::Stream::following_seed(self.origin, prior, groups).ok_or(Error::Stats)?;
        Ok(Round {
            config: Comparison {
                groups,
                seed,
                workers,
                ..self.config
            },
            width: self.width,
            origin: self.origin,
            pilot: n,
            prior,
        })
    }
}

struct Round {
    config: Comparison,
    width: f64,
    origin: u64,
    pilot: usize,
    prior: usize,
}

#[derive(Default)]
struct ListGroup {
    models: Vec<usize>,
    edges: BTreeSet<(usize, usize)>,
    differences: BTreeSet<(usize, usize)>,
}

impl Round {
    fn evaluate<'a>(
        self,
        base: Candidate<'a>,
        lists: impl ExactSizeIterator<Item = (Vec<(usize, Candidate<'a>)>, Option<usize>, usize)>,
    ) -> Result<(Vec<GearCheck<'a>>, usize, usize), Failure> {
        let Self {
            config,
            width,
            origin,
            pilot,
            prior,
        } = self;
        if !width.is_finite() || width < 0. {
            return Err(Error::Stats.into());
        }
        base.build.check_variable_talents(config.branch)?;
        let mut inputs = vec![base];
        let mut keys = BTreeMap::from([(vector(base, base)?, 0)]);
        let mut groups = BTreeMap::<Reverse<usize>, ListGroup>::new();
        let mut lengths = vec![0usize];
        let mut plans = Vec::with_capacity(lists.len());
        for (finalists, pick, n) in lists {
            if groups.len() == 2 && !groups.contains_key(&Reverse(n)) {
                return Err(Error::Stats.into());
            }
            let group = groups.entry(Reverse(n)).or_default();
            if finalists.is_empty() || finalists.len() - 1 > config.batch_size {
                return Err(Error::Stats.into());
            }
            let mut ids = Vec::with_capacity(finalists.len());
            for &(local, row) in &finalists {
                let key = vector(base, row)?;
                let id = *keys.entry(key).or_insert_with(|| {
                    inputs.push(row);
                    lengths.push(0);
                    inputs.len() - 1
                });
                if (local == 0 && id != 0) || id > config.batch_size {
                    return Err(Error::Stats.into());
                }
                lengths[id] = lengths[id].max(n);
                let id = group
                    .models
                    .iter()
                    .position(|m| *m == id)
                    .unwrap_or_else(|| {
                        group.models.push(id);
                        group.models.len() - 1
                    });
                if local != 0 && id == 0 {
                    // A purchase equivalent to equipped still has a paired
                    // estimate, including the nonzero unpaired uncertainty.
                    group.edges.insert((0, 0));
                }
                ids.push(id);
            }
            let slot = super::pick_slot(&finalists, pick)?;
            if let Some(i) = slot {
                group.edges.extend(ids.iter().map(|&id| (ids[i], id)));
                Differences::plan(&ids, &mut group.differences);
            }
            plans.push((finalists, ids, slot, pick, n));
        }
        let work = lengths
            .into_iter()
            .try_fold(0usize, usize::checked_add)
            .ok_or(Error::Overflow)?;
        let prefixes = groups
            .iter_mut()
            .map(|(&Reverse(n), group)| Prefix {
                groups: n,
                models: std::mem::take(&mut group.models),
                edges: group.edges.iter().copied().collect(),
                differences: std::mem::take(&mut group.differences),
            })
            .collect();
        let scores = config.compare_prefixes(&inputs, prefixes)?;
        let outputs = groups
            .into_iter()
            .zip(scores)
            .map(|((Reverse(n), group), (scores, gains, errors))| {
                let paired: BTreeMap<_, _> = group.edges.into_iter().zip(gains).collect();
                (n, (scores, paired, errors))
            })
            .collect::<BTreeMap<_, _>>();
        let mut checks = Vec::with_capacity(plans.len());
        for (finalists, ids, slot, pick, groups) in plans {
            let (scores, paired, errors) = outputs.get(&groups).ok_or(Error::Stats)?;
            let mut local = Vec::with_capacity(ids.len());
            let mut pairs = Vec::with_capacity(ids.len());
            for (position, &id) in ids.iter().enumerate() {
                let mut score = scores[id];
                if position != 0 && id == 0 {
                    score.gain = paired[&(0, 0)];
                }
                local.push(score);
                if let Some(i) = slot {
                    pairs.push(paired[&(ids[i], id)]);
                }
            }
            let ranked = Comparison::order_scores(&local, &pairs, slot, width, |i| ids[i], errors)?;
            checks.push(GearCheck {
                ranking: reindex(ranked, &finalists),
                finalists,
                config: Comparison { groups, ..config },
                width,
                pick,
                origin,
                pilot,
                reserved: prior.checked_add(groups).ok_or(Error::Overflow)?,
                pilot_gaps: Box::default(),
                focused: None,
            });
        }
        Ok((checks, inputs.len(), work))
    }
}

#[cfg(test)]
mod focus;
#[cfg(test)]
mod tests {
    use super::super::{
        tests::{base, config, gear, HAND},
        ItemStats,
    };
    use super::*;
    use crate::fury::{priority::Branch, rotation::Grid, Fury};

    pub(super) fn build(hero: u32) -> Fury {
        Fury::new(&[(112261, 1), (112265, 1), (112277, 1), (hero, 1)]).unwrap()
    }

    #[test]
    fn prefixes_reject_missing_baselines_invalid_spans_and_edges() {
        let build = build(117400);
        let inputs = [base(&build); 2];
        let cfg = config(Branch::Thane);
        let plan = |groups, models, edges| Prefix {
            groups,
            models,
            edges,
            differences: BTreeSet::new(),
        };
        let full = || plan(cfg.groups, vec![0, 1], vec![(0, 1)]);
        assert!(cfg.compare_prefixes(&inputs, vec![]).is_err());
        assert!(cfg
            .compare_prefixes(&inputs, vec![full(), full(), full()])
            .is_err());
        assert!(cfg
            .compare_prefixes(&inputs, vec![plan(16, vec![0], vec![])])
            .is_err());
        for malformed in [
            plan(1, vec![0], vec![]),
            plan(33, vec![0], vec![]),
            plan(16, vec![0, 1, 0], vec![]),
            plan(16, vec![1, 0], vec![]),
            plan(16, vec![], vec![]),
            plan(16, vec![0, 2], vec![]),
            plan(16, vec![0], vec![(1, 0)]),
            plan(16, vec![0], vec![(0, 1)]),
        ] {
            assert!(cfg
                .compare_prefixes(&inputs, vec![full(), malformed])
                .is_err());
        }
    }

    pub(super) fn item(strength: f64) -> [ItemStats; 1] {
        [ItemStats {
            strength,
            ..Default::default()
        }]
    }

    pub(super) fn copy_check<'a>(c: &GearCheck<'a>) -> GearCheck<'a> {
        GearCheck {
            finalists: c.finalists.clone(),
            config: c.config,
            width: c.width,
            ranking: c.ranking.clone(),
            pick: c.pick,
            origin: c.origin,
            pilot: c.pilot,
            reserved: c.reserved,
            pilot_gaps: c.pilot_gaps.clone(),
            focused: c.focused,
        }
    }

    #[test]
    fn aligned_mixed_lengths_match_a_fresh_direct_check_at_fixed_offset() {
        let baseline = item(35.);
        let mut items = [35., 40., 65., 80.].map(item);
        items[1][0].ratings[0] = 45.;
        items[2][0].ratings[1] = 90.;
        let lists = [&items[..3], &items[1..], &items[..0]];
        for (branch, hero) in [(Branch::Thane, 117400), (Branch::Slayer, 117411)] {
            let build = build(hero);
            let actor = Candidate {
                items: &baseline,
                ..base(&build)
            };
            let cfg = Comparison {
                groups: 2,
                workers: 1,
                batch_size: 3,
                ..config(branch)
            };
            let screen = |i: usize| actor.screen_gear(lists[i], 1, gear).unwrap();
            let (initial, _) =
                GearScreen::verify_many((0..lists.len()).map(screen).collect(), cfg, 2.).unwrap();
            let confirm = |groups| {
                GearCheck::confirm_many(initial.iter().map(copy_check).collect(), groups, 1)
                    .unwrap()
                    .0
            };
            let short = confirm(4);
            let long = confirm(8);
            let mixed = || vec![copy_check(&short[0]), copy_check(&long[1])];
            assert!(GearCheck::confirm_many(mixed(), 11, 1).is_err());
            // Compute the reference stream directly from the block increment.
            let expected = Comparison {
                seed: cfg
                    .seed
                    .wrapping_add((0x9e37_79b9_7f4a_7c15u64 << 32).wrapping_mul(10)),
                groups: 11,
                ..cfg
            };
            let singles = lists.map(|list| {
                actor
                    .screen_gear(list, 1, gear)
                    .unwrap()
                    .verify_paired(expected, 2.)
                    .unwrap()
            });
            for mask in 0..8 {
                let jobs = |i: usize| {
                    copy_check(if mask & (1 << i) == 0 {
                        &short[i]
                    } else {
                        &long[i]
                    })
                };
                let order = if mask & 1 == 0 { [0, 1, 2] } else { [2, 1, 0] };
                let workers = 1 + mask % 3;
                let (actual, unique, work) =
                    GearCheck::confirm_aligned(order.map(jobs).into(), 2, 11, workers).unwrap();
                assert_eq!((actual.len(), unique, work), (3, 4, 44));
                for (i, c) in order.into_iter().zip(actual) {
                    assert_eq!(c.ranking(), singles[i].ranking());
                    assert_eq!(c.pick, singles[i].pick);
                    assert_eq!(c.config.workers, workers);
                    assert_eq!((c.seed(), c.groups()), (expected.seed, 11));
                    assert_eq!((c.pilot, c.reserved, c.origin), (2, 21, cfg.seed));
                    assert!(GearCheck::confirm_aligned(vec![c], 2, 16, 1).is_err());
                }
            }
            let (solo, unique, work) =
                GearCheck::confirm_aligned(vec![copy_check(&short[0])], 2, 11, 1).unwrap();
            assert_eq!(solo[0].ranking(), singles[0].ranking());
            assert_eq!((unique, work), (3, 33));
        }
    }

    #[test]
    fn aligned_rejects_relabelled_history_settings_and_ranges() {
        let build = build(117400);
        let baseline = item(35.);
        let items = [40., 80.].map(item);
        let actor = Candidate {
            items: &baseline,
            ..base(&build)
        };
        let check = |groups| {
            actor
                .screen_gear(&items, 1, gear)
                .unwrap()
                .verify_paired(
                    Comparison {
                        groups,
                        workers: 1,
                        ..config(Branch::Thane)
                    },
                    2.,
                )
                .unwrap()
        };
        let short = check(5).confirm(10).unwrap();
        let reject = |wrong| {
            assert!(GearCheck::confirm_aligned(vec![copy_check(&short), wrong], 5, 21, 1).is_err())
        };
        reject(check(5));
        reject(check(5).confirm(15).unwrap());
        // Same start, seed and reservation as 5 + 10, but a different pilot.
        let staged = check(2).confirm(3).unwrap().confirm(10).unwrap();
        assert_eq!(
            (staged.seed(), staged.reserved),
            (short.seed(), short.reserved)
        );
        assert!(GearCheck::confirm_aligned(vec![copy_check(&staged)], 5, 21, 1).is_err());
        reject(staged);
        assert!(GearCheck::confirm_aligned(Vec::new(), 5, 21, 1).is_err());
        for (n, m, w) in [
            (5, 20, 1),
            (5, 19, 1),
            (5, 21, 0),
            (5, usize::MAX, 1),
            (usize::MAX, 21, 1),
        ] {
            assert!(GearCheck::confirm_aligned(vec![copy_check(&short)], n, m, w).is_err());
        }
        let edits: [fn(&mut GearCheck<'_>); 12] = [
            |c| {
                c.origin += 1;
                c.config.seed += 1;
            },
            |c| c.reserved += 1,
            |c| c.width = 2.0_f64.next_up(),
            |c| c.config.seed += 1,
            |c| c.config.branch = Branch::Slayer,
            |c| c.config.timing.queue_ms ^= 1,
            |c| c.config.duration_us += 1,
            |c| c.config.batch_size += 1,
            |c| c.finalists[0].1.race = "dwarf",
            |c| c.finalists[1].1.full_plate = false,
            |c| c.pick = Some(999),
            |c| c.pilot += 1,
        ];
        for edit in edits {
            let mut wrong = copy_check(&short);
            edit(&mut wrong);
            reject(wrong);
        }
    }

    #[test]
    fn aligned_budget_covers_exactly_the_available_u32_blocks() {
        let build = build(117411);
        let baseline = item(35.);
        let actor = Candidate {
            items: &baseline,
            ..base(&build)
        };
        let mut c = actor
            .screen_gear(&[], 1, gear)
            .unwrap()
            .verify_paired(config(Branch::Slayer), 2.)
            .unwrap();
        let mut state = 0x9c01a4b7u32;
        for _ in 0..2048 {
            state = state.wrapping_mul(1664525).wrapping_add(1013904223);
            let n = 2 + state as usize / 10;
            c.pilot = n;
            let cap = u32::MAX as usize - 5 * n;
            assert!(c.aligned_round(n, 4 * n, 1).is_err());
            assert!(c.aligned_round(n, cap + 1, 1).is_err());
            let round = c.aligned_round(n, cap, 1).unwrap();
            assert_eq!(round.prior, 5 * n);
            assert_eq!(round.config.groups, cap);
            assert_eq!(
                round.config.seed,
                c.origin
                    .wrapping_add((0x9e37_79b9_7f4a_7c15u64 << 32).wrapping_mul(5 * n as u64))
            );
        }
        for n in [0, 1] {
            c.pilot = n;
            assert!(c.aligned_round(n, 8, 1).is_err());
        }
    }

    #[test]
    fn confirmation_matches_separate_disjoint_rounds_with_or_without_a_pick() {
        use super::super::{GearRow, Stream};
        let bits = |row: &GearRow| {
            let score = row.score;
            let s = row.standing;
            (
                [
                    s.paired_dps,
                    s.gain_pct,
                    s.standard_error_pp,
                    score.dps,
                    score.standard_error,
                    score.gain.percent,
                    score.gain.standard_error_pp,
                    score.gain.unpaired_error_pp,
                ]
                .map(f64::to_bits),
                row.against_pick.map(|(_, g)| {
                    [g.percent, g.standard_error_pp, g.unpaired_error_pp].map(f64::to_bits)
                }),
            )
        };
        let equipped = item(35.);
        let first = [35., 40., 90., 1., 80., 85.].map(item);
        let other = [35., 85., 40.].map(item);
        for (branch, hero) in [(Branch::Thane, 117400), (Branch::Slayer, 117411)] {
            let b = build(hero);
            let actor = Candidate {
                items: &equipped,
                ..base(&b)
            };
            let cfg = Comparison {
                batch_size: 5,
                groups: 4,
                workers: 1,
                ..config(branch)
            };
            let screen = |rows| actor.screen_gear(rows, 1, gear).unwrap();
            let (mut joined, n) = GearScreen::verify_many(
                vec![screen(&first), screen(&other), screen(&[])],
                cfg,
                1.5,
            )
            .unwrap();
            assert_eq!(n, 5);
            joined.push(
                screen(&other)
                    .verify(Comparison { workers: 2, ..cfg }, 1.5)
                    .unwrap(),
            );
            joined.push(screen(&first[..1]).verify_paired(cfg, 1.5).unwrap());
            let mut single = joined.iter().map(copy_check).collect::<Vec<_>>();
            let mut used = cfg.groups;
            for (groups, workers) in [(8, 2), (16, 1)] {
                let (next, count) = GearCheck::confirm_many(joined, groups, workers).unwrap();
                joined = next;
                assert_eq!((joined.len(), count), (5, 5));
                single = single
                    .into_iter()
                    .map(|one| one.confirm_with_workers(groups, 1).unwrap())
                    .collect();
                for (i, (c, reference)) in joined.iter().zip(&single).enumerate() {
                    assert_eq!(c.pick, [Some(3), Some(2), None, None, Some(1)][i]);
                    assert_eq!(c.config.workers, workers);
                    assert_eq!(c.width, 1.5);
                    assert_eq!(c.origin, cfg.seed);
                    assert_eq!(c.reserved, used + groups);
                    assert_eq!(c.groups(), groups);
                    assert_eq!(
                        c.seed(),
                        Stream::following_seed(cfg.seed, used, groups).unwrap()
                    );
                    assert_eq!(c.ranking(), reference.ranking());
                    assert!(c
                        .ranking()
                        .iter()
                        .map(bits)
                        .eq(reference.ranking().iter().map(bits)));
                    assert_eq!(c.unresolved(), reference.unresolved());
                    assert_eq!(c.needs_refinement(), reference.needs_refinement());
                }
                used += groups;
            }
            // Exercise the standalone path after more than one shared range.
            let unpaired = joined.remove(3).confirm(32).unwrap();
            assert_eq!(
                unpaired.ranking(),
                single.remove(3).confirm(32).unwrap().ranking()
            );
            assert!(unpaired.ranking().iter().all(|r| r.against_pick.is_none()));
        }
    }

    #[test]
    fn confirmation_rejects_mismatched_history_settings_and_inputs() {
        let b = build(117400);
        let equipped = item(35.);
        let options = [item(40.), item(45.), item(55.)];
        let actor = Candidate {
            items: &equipped,
            ..base(&b)
        };
        let cfg = Comparison {
            groups: 3,
            ..config(Branch::Thane)
        };
        let check = actor
            .screen_gear(&options[..2], 1, gear)
            .unwrap()
            .verify_paired(cfg, 2.)
            .unwrap();
        let other = actor
            .screen_gear(&options[1..], 1, gear)
            .unwrap()
            .verify_paired(cfg, 2.)
            .unwrap();
        assert!(GearCheck::confirm_many(vec![copy_check(&check), other], 4, 1).is_err());
        assert!(GearCheck::confirm_many(Vec::new(), 4, 1).is_err());
        for (groups, workers) in [(4, 0), (2, 1), (3, 1), (usize::MAX, 1)] {
            assert!(GearCheck::confirm_many(vec![copy_check(&check)], groups, workers).is_err());
        }
        let mut exhausted = copy_check(&check);
        exhausted.reserved = u32::MAX as usize - 1;
        assert!(GearCheck::confirm_many(vec![exhausted], 4, 1).is_err());
        let reject = |wrong| {
            assert!(GearCheck::confirm_many(vec![copy_check(&check), wrong], 4, 1).is_err());
        };
        let edits: [fn(&mut GearCheck<'_>); 12] = [
            |c| c.origin += 1,
            |c| c.reserved += 1,
            |c| c.width = 2.0_f64.next_up(),
            |c| c.config.seed += 1,
            |c| c.config.groups -= 1,
            |c| c.config.branch = Branch::Slayer,
            |c| c.config.timing.queue_ms ^= 1,
            |c| c.config.duration_us += 1,
            |c| c.config.batch_size += 1,
            |c| c.finalists[0].1.race = "dwarf",
            |c| c.finalists[1].1.full_plate = false,
            |c| c.pick = Some(999),
        ];
        for edit in edits {
            let mut wrong = copy_check(&check);
            edit(&mut wrong);
            reject(wrong);
        }
        let mut wrong = copy_check(&check);
        wrong.finalists[0].1.items = &options[0];
        reject(wrong);
    }

    #[test]
    fn both_branches_preserve_local_picks_and_independent_confirmation() {
        let equipped = item(35.);
        let first = [40., 35., 80., 40., 90., 10., 75., 25.].map(item);
        let second = [35., 25., 40., 80.].map(item);
        let mut reordered = first;
        reordered.reverse();
        let same = [item(35.)];
        let selections: [&[_]; 6] = [&first, &second, &[], &reordered, &same, &first];
        for (branch, hero) in [(Branch::Thane, 117400), (Branch::Slayer, 117411)] {
            let a = build(hero);
            let b = build(hero);
            let make = || {
                selections
                    .iter()
                    .enumerate()
                    .map(|(i, rows)| {
                        let actor = Candidate {
                            items: &equipped,
                            ..base(if i % 2 == 0 { &a } else { &b })
                        };
                        actor.screen_gear(*rows, 1, gear).unwrap()
                    })
                    .collect::<Vec<_>>()
            };
            let cfg = Comparison {
                groups: 8,
                batch_size: 5,
                ..config(branch)
            };
            let (checks, count) = GearScreen::verify_many(make(), cfg, 2.).unwrap();
            assert_eq!(count, 6);
            assert_eq!(checks.len(), selections.len());
            assert_eq!(
                checks.iter().map(|c| c.pick).collect::<Vec<_>>(),
                [Some(5), Some(4), None, Some(4), Some(1), Some(5)]
            );
            for (check, single) in checks.into_iter().zip(make()) {
                let control = single
                    .verify_paired(Comparison { workers: 1, ..cfg }, 2.)
                    .unwrap();
                assert_eq!(check.ranking(), control.ranking());
                assert_eq!(check.unresolved(), control.unresolved());
                assert_eq!(check.needs_refinement(), control.needs_refinement());
                assert_eq!((check.seed(), check.groups()), (cfg.seed, cfg.groups));
                let next = check.confirm_with_workers(16, 2).unwrap();
                let expected = control.confirm(16).unwrap();
                assert_eq!(next.config.workers, 2);
                assert_eq!(next.seed(), expected.seed());
                assert_eq!(next.ranking(), expected.ranking());
                assert_eq!(next.unresolved(), expected.unresolved());
            }
        }
    }

    #[test]
    fn equality_uses_exact_columns_and_caps_the_union_before_sampling() {
        let rows = [item(35.); 2];
        let b = build(117400);
        let actor = Candidate {
            items: &rows[0],
            ..base(&b)
        };
        let mut options = [item(35.); 7];
        options[0][0].strength = 35.0_f64.next_up();
        options[1][0].armor = 1.;
        options[2][0].bonus_armor = 1.;
        for i in 0..4 {
            options[i + 3][0].ratings[i] = 1.;
        }
        let make = || {
            vec![
                actor.screen_gear(&options[..4], 1, gear).unwrap(),
                actor.screen_gear(&options[3..], 1, gear).unwrap(),
            ]
        };
        let cfg = Comparison {
            groups: 3,
            batch_size: 7,
            ..config(Branch::Thane)
        };
        let planned = make()
            .iter()
            .map(|s| s.plate_keys().unwrap())
            .collect::<Vec<_>>();
        let (checks, n) = GearScreen::verify_many(make(), cfg, 2.).unwrap();
        assert_eq!(n, 8);
        let all: BTreeSet<_> = planned.iter().flatten().copied().collect();
        assert_eq!(all.len() + 1, n);
        for (mut keys, c) in planned.into_iter().zip(checks) {
            let mut verified = c.plate_keys().unwrap();
            keys.sort_unstable();
            verified.sort_unstable();
            assert_eq!(verified, keys);
        }
        let short = Comparison {
            batch_size: 6,
            ..cfg
        };
        assert!(GearScreen::verify_many(make(), short, 2.).is_err());
        let duplicates = [item(35.); 3];
        let local = actor.screen_gear(&duplicates, 1, gear).unwrap();
        assert!(local.plate_keys().unwrap().is_empty());
        assert!(GearScreen::verify_many(vec![local], config(Branch::Thane), 2.).is_err());
        assert!(GearScreen::verify_many(Vec::new(), cfg, 2.).is_err());
        for width in [-1., f64::NAN] {
            assert!(GearScreen::verify_many(make(), cfg, width).is_err());
        }
        for wrong in [
            Comparison { workers: 0, ..cfg },
            Comparison {
                branch: Branch::Slayer,
                ..cfg
            },
            Comparison { groups: 1, ..cfg },
        ] {
            assert!(GearScreen::verify_many(make(), wrong, 2.).is_err());
        }
        for edges in [vec![(0, 1)], vec![(1, 0)]] {
            assert!(cfg.compare_edges(&[actor], edges, BTreeSet::new()).is_err());
        }
    }

    #[test]
    fn reject_mixed_profiles_including_weapon_order_and_resolution() {
        let a = build(117400);
        let b = build(117411);
        let items = item(35.);
        let other = item(36.);
        let twin = [items[0]; 2];
        let actor = Candidate {
            items: &items,
            ..base(&a)
        };
        let weapon = Weapon {
            min: HAND.min + 1.,
            ..HAND
        };
        let empty = |equipped| GearScreen {
            equipped,
            best: Vec::new(),
        };
        let cfg = Comparison {
            groups: 3,
            ..config(Branch::Thane)
        };
        let (one, n) = GearScreen::verify_many(vec![empty(actor)], cfg, 0.).unwrap();
        assert_eq!((one.len(), n, one[0].ranking().len()), (1, 1, 1));
        for change in [
            Candidate { build: &b, ..actor },
            Candidate {
                items: &[],
                ..actor
            },
            Candidate {
                items: &twin,
                ..actor
            },
            Candidate {
                items: &other,
                ..actor
            },
            Candidate {
                race: "dwarf",
                ..actor
            },
            Candidate {
                full_plate: false,
                ..actor
            },
            Candidate {
                weapons: [&HAND, &weapon],
                ..actor
            },
            Candidate {
                weapons: [&weapon, &HAND],
                ..actor
            },
            Candidate {
                resolution: Grid::Two.into(),
                ..actor
            },
            {
                let mut c = actor;
                c.target.health_pct = 35.;
                c
            },
            {
                let mut c = actor;
                c.resolution.weapon_bins = 2;
                c
            },
        ] {
            assert!(GearScreen::verify_many(vec![empty(actor), empty(change)], cfg, 2.).is_err());
        }
        let options = [item(41.)];
        let mut mixed = actor.screen_gear(&options, 1, gear).unwrap();
        mixed.best[0].value.weapons = [&weapon, &HAND];
        assert!(GearScreen::verify_many(vec![mixed], cfg, 2.).is_err());
    }
    #[test]
    fn prefixes_match_standalone_checks_for_both_branches_and_same_seed() {
        let baseline = item(35.);
        let mut options = [35., 40., 65., 65., 90., 110.].map(item);
        options[2][0].ratings[0] = 45.;
        options[3][0].ratings[1] = 90.;
        for (branch, hero) in [(Branch::Thane, 117400), (Branch::Slayer, 117411)] {
            let build = build(hero);
            let actor = Candidate {
                items: &baseline,
                ..base(&build)
            };
            let cfg = Comparison {
                groups: 3,
                batch_size: 5,
                workers: 1,
                ..config(branch)
            };
            let rows = [
                &options[1..4],
                &options[..3],
                &options[3..],
                &options[2..3],
                &options[..0],
            ];
            let (initial, n) = GearScreen::verify_many(
                rows.iter()
                    .map(|list| actor.screen_gear(list, 1, gear).unwrap())
                    .collect(),
                cfg,
                2.,
            )
            .unwrap();
            assert_eq!(n, 6);
            let lengths = [7, 13, 7, 13, 7];
            // Only 35,40 and the crit alternative at 65 need 13 groups.
            let expected: Vec<_> = initial
                .iter()
                .zip(lengths)
                .map(|(c, n)| copy_check(c).confirm_with_workers(n, 1).unwrap())
                .collect();
            for (workers, order) in [
                (1, [0, 1, 2, 3, 4]),
                (3, [3, 1, 2, 0, 4]),
                (2, [4, 2, 1, 3, 0]),
            ] {
                let jobs = order.map(|i| (copy_check(&initial[i]), lengths[i]));
                let (actual, unique, work) =
                    GearCheck::confirm_prefixes(Vec::from(jobs), workers).unwrap();
                assert_eq!((actual.len(), unique, work), (5, 6, 3 * 13 + 3 * 7));
                for (i, c) in order.into_iter().zip(actual) {
                    let reference = &expected[i];
                    assert_eq!(c.ranking(), reference.ranking());
                    assert_eq!(c.seed(), reference.seed());
                    assert_ne!(c.seed(), initial[i].seed());
                    assert_eq!(c.groups(), lengths[i]);
                    assert_eq!(c.reserved, cfg.groups + lengths[i]);
                    assert_eq!(c.pick, reference.pick);
                    assert_eq!(c.config.workers, workers);
                    assert_eq!(
                        c.next_round(17, 1).unwrap().0.seed,
                        reference.next_round(17, 1).unwrap().0.seed
                    );
                }
            }
        }
    }

    #[test]
    fn prefixes_reject_excess_lengths_unfunded_unions_and_short_passes() {
        let baseline = item(35.);
        let options = [40., 80., 90.].map(item);
        let b = build(117411);
        let actor = Candidate {
            items: &baseline,
            ..base(&b)
        };
        let cfg = Comparison {
            groups: 2,
            batch_size: 2,
            workers: 1,
            ..config(Branch::Slayer)
        };
        let checks = options.each_ref().map(|row| {
            actor
                .screen_gear(std::slice::from_ref(row), 1, gear)
                .unwrap()
                .verify_paired(cfg, 2.)
                .unwrap()
        });
        for lengths in [
            [2, 4, 4],
            [4, 2, 4],
            [3, 4, 5],
            [5, 4, 3],
            [5, 5, usize::MAX],
        ] {
            let jobs = lengths.map(|n| (copy_check(&checks[0]), n));
            assert!(GearCheck::confirm_prefixes(Vec::from(jobs), 1).is_err());
        }
        let jobs = checks.into_iter().zip([6, 3, 3]).collect();
        assert!(GearCheck::confirm_prefixes(jobs, 1).is_err());
        assert!(GearCheck::confirm_prefixes(Vec::new(), 1).is_err());
    }

    #[test]
    fn prefixes_count_overlapping_inputs_at_their_longest_length() {
        let baseline = item(15.);
        let b = build(117400);
        let actor = Candidate {
            items: &baseline,
            ..base(&b)
        };
        let cfg = Comparison {
            groups: 2,
            batch_size: 5,
            workers: 1,
            ..config(Branch::Thane)
        };
        let pool = [15., 30., 50., 75., 100., 150.].map(item);
        let mut state = 0x5bad2211_u32;
        let mut draw = || {
            state = state.wrapping_mul(1664525).wrapping_add(1013904223);
            state as usize
        };
        let lists: Vec<_> = (0..12)
            .map(|_| {
                (0..draw() % 6)
                    .map(|_| pool[draw() % pool.len()])
                    .collect::<Vec<_>>()
            })
            .collect();
        let initial = GearScreen::verify_many(
            lists
                .iter()
                .map(|l| actor.screen_gear(l, 1, gear).unwrap())
                .collect(),
            cfg,
            2.,
        )
        .unwrap()
        .0;
        let run = |lengths: &[usize]| {
            GearCheck::confirm_prefixes(
                initial
                    .iter()
                    .zip(lengths)
                    .map(|(c, &n)| (copy_check(c), n))
                    .collect(),
                1,
            )
            .unwrap()
        };
        let short = run(&[3; 12]).0;
        let long = run(&[6; 12]).0;
        for _ in 0..8 {
            let lengths: [usize; 12] =
                std::array::from_fn(|_| if draw() & 128 == 0 { 3 } else { 6 });
            let mut work = BTreeMap::new();
            for (list, n) in lists.iter().zip(lengths) {
                for row in list.iter().chain(std::iter::once(&baseline)) {
                    let len = work.entry(row[0].strength.to_bits()).or_insert(0);
                    *len = (*len).max(n);
                }
            }
            let (results, unique, samples) = run(&lengths);
            assert_eq!(unique, work.len());
            assert_eq!(samples, work.values().sum::<usize>());
            for (i, n) in lengths.into_iter().enumerate() {
                let reference = if n == 3 { &short[i] } else { &long[i] };
                assert_eq!(results[i].ranking(), reference.ranking());
            }
        }
    }
}
