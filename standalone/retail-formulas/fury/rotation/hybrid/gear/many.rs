//! Multiple frozen shortlists for a single actor. Group samples never
//! leave the reducer. Only unique stat vectors and requested contrasts do.
use super::super::paired::Differences;
use super::{reindex, Candidate, Comparison, Error, Failure, GearCheck, GearScreen, Weapon};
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
            reserved: config.groups,
        };
        round.evaluate(
            base,
            screens.into_iter().map(|screen| {
                let pick = screen.best.first().map(|r| r.index + 1);
                (screen.finalists(), pick)
            }),
        )
    }
}

impl<'a> GearCheck<'a> {
    /// Plan only pending confirmations, including every original finalist
    /// regardless of rank. The keys have the same scope as GearScreen's.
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
        let first = checks.first().ok_or(Error::Stats)?;
        if checks.iter().skip(1).any(|c| {
            c.origin != first.origin
                || c.reserved != first.reserved
                || c.width.to_bits() != first.width.to_bits()
                || c.config.seed != first.config.seed
                || c.config.groups != first.config.groups
                || c.config.branch != first.config.branch
                || c.config.timing != first.config.timing
                || c.config.duration_us != first.config.duration_us
                || c.config.batch_size != first.config.batch_size
        }) {
            return Err(Error::Stats.into());
        }
        let base = first.finalists.first().ok_or(Error::Stats)?.1;
        let (config, reserved) = first.next_round(groups, workers)?;
        let round = Round {
            config,
            width: first.width,
            origin: first.origin,
            reserved,
        };
        // Discard the previous scores. Reuse only the frozen candidates
        // and their formula references, never the observed winners.
        round.evaluate(base, checks.into_iter().map(|c| (c.finalists, c.pick)))
    }
}

struct Round {
    config: Comparison,
    width: f64,
    origin: u64,
    reserved: usize,
}

impl Round {
    fn evaluate<'a>(
        self,
        base: Candidate<'a>,
        lists: impl ExactSizeIterator<Item = (Vec<(usize, Candidate<'a>)>, Option<usize>)>,
    ) -> Result<(Vec<GearCheck<'a>>, usize), Failure> {
        let Self {
            config,
            width,
            origin,
            reserved,
        } = self;
        if !width.is_finite() || width < 0. {
            return Err(Error::Stats.into());
        }
        base.build.check_variable_talents(config.branch)?;
        let mut inputs = vec![base];
        let mut keys = BTreeMap::from([(vector(base, base)?, 0)]);
        let mut edges = BTreeSet::new();
        let mut contrasts = BTreeSet::new();
        let mut plans = Vec::with_capacity(lists.len());
        for (finalists, pick) in lists {
            if finalists.is_empty() || finalists.len() - 1 > config.batch_size {
                return Err(Error::Stats.into());
            }
            let mut ids = Vec::with_capacity(finalists.len());
            for &(local, row) in &finalists {
                let key = vector(base, row)?;
                let id = *keys.entry(key).or_insert_with(|| {
                    inputs.push(row);
                    inputs.len() - 1
                });
                if (local == 0 && id != 0) || id > config.batch_size {
                    return Err(Error::Stats.into());
                }
                if local != 0 && id == 0 {
                    // A purchase equivalent to equipped still has a paired
                    // estimate, including the nonzero unpaired uncertainty.
                    edges.insert((0, 0));
                }
                ids.push(id);
            }
            let slot = super::pick_slot(&finalists, pick)?;
            if let Some(i) = slot {
                edges.extend(ids.iter().map(|&id| (ids[i], id)));
                Differences::plan(&ids, &mut contrasts);
            }
            plans.push((finalists, ids, slot, pick));
        }

        let (scores, gains, errors) =
            config.compare_edges(&inputs, edges.iter().copied().collect(), contrasts)?;
        let paired: BTreeMap<_, _> = edges.into_iter().zip(gains).collect();
        let mut checks = Vec::with_capacity(plans.len());
        for (finalists, ids, slot, pick) in plans {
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
            let ranked =
                Comparison::order_scores(&local, &pairs, slot, width, |i| ids[i], &errors)?;
            checks.push(GearCheck {
                ranking: reindex(ranked, &finalists),
                finalists,
                config,
                width,
                pick,
                origin,
                reserved,
            });
        }
        Ok((checks, inputs.len()))
    }
}

#[cfg(test)]
mod tests {
    use super::super::{
        tests::{base, config, gear, HAND},
        ItemStats,
    };
    use super::*;
    use crate::fury::{priority::Branch, rotation::Grid, Fury};

    fn build(hero: u32) -> Fury {
        Fury::new(&[(112261, 1), (112265, 1), (112277, 1), (hero, 1)]).unwrap()
    }

    fn item(strength: f64) -> [ItemStats; 1] {
        [ItemStats {
            strength,
            ..Default::default()
        }]
    }

    fn copy_check<'a>(c: &GearCheck<'a>) -> GearCheck<'a> {
        GearCheck {
            finalists: c.finalists.clone(),
            config: c.config,
            width: c.width,
            ranking: c.ranking.clone(),
            pick: c.pick,
            origin: c.origin,
            reserved: c.reserved,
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
}
