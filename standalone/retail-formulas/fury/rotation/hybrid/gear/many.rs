//! Multiple frozen shortlists for a single actor. Group samples never
//! leave the reducer. Only unique stat vectors and requested contrasts do.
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

impl<'a> GearScreen<'a> {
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
        if !width.is_finite() || width < 0. {
            return Err(Error::Stats.into());
        }
        base.build.check_variable_talents(config.branch)?;
        let mut inputs = vec![base];
        let mut keys = BTreeMap::from([(vector(base, base)?, 0)]);
        let mut edges = BTreeSet::new();
        let mut plans = Vec::with_capacity(screens.len());
        for screen in screens {
            if screen.best.len() > config.batch_size {
                return Err(Error::Stats.into());
            }
            let pick = screen.best.first().map(|r| r.index + 1);
            let finalists = screen.finalists();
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
            }
            plans.push((finalists, ids, slot, pick));
        }

        let (scores, gains) = config.compare_edges(&inputs, edges.iter().copied().collect())?;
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
            let ranked = Comparison::order_scores(&local, &pairs, slot, width)?;
            checks.push(GearCheck {
                ranking: reindex(ranked, &finalists),
                finalists,
                config,
                width,
                pick,
                origin: config.seed,
                reserved: config.groups,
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
        assert_eq!(GearScreen::verify_many(make(), cfg, 2.).unwrap().1, 8);
        let short = Comparison {
            batch_size: 6,
            ..cfg
        };
        assert!(GearScreen::verify_many(make(), short, 2.).is_err());
        let duplicates = [item(35.); 3];
        let local = actor.screen_gear(&duplicates, 1, gear).unwrap();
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
            assert!(cfg.compare_edges(&[actor], edges).is_err());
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
