use super::super::tests::{base, config, gear};
use super::{
    tests::{build, copy_check, item},
    *,
};
use crate::fury::priority::Branch;
use crate::selection::rounds::Plan;

fn plan(n: usize, depth: usize) -> Plan {
    Plan::new(n, Some(depth))
        .unwrap()
        .with_final_focus()
        .unwrap()
}

#[test]
fn shared_focus_preserves_ties_ids_and_every_retained_score() {
    let baseline = item(15.);
    let a = [5., 2000., 30., 40., 50., 2000.].map(item);
    let b = [45., 50., 2000., 42., 2000.].map(item);
    let lists = [&a[..], &b[..]];
    for (branch, hero) in [(Branch::Thane, 117400), (Branch::Slayer, 117411)] {
        let build = build(hero);
        let actor = Candidate {
            items: &baseline,
            ..base(&build)
        };
        let cfg = Comparison {
            groups: 2,
            workers: 1,
            batch_size: 8,
            ..config(branch)
        };
        let screens = lists.map(|items| actor.screen_gear(items, 1, gear).unwrap());
        let (pilot, _) = GearScreen::verify_many(screens.into(), cfg, 2.).unwrap();
        let jobs = pilot.into_iter().zip([4, 8]).collect();
        let (refined, _, _) = GearCheck::confirm_prefixes(jobs, 2).unwrap();
        let (all, vectors, work) =
            GearCheck::confirm_aligned(refined.iter().map(copy_check).collect(), 2, 11, 1).unwrap();
        assert_eq!((vectors, work), (7, 77));
        for workers in [1, 3] {
            let focus = refined
                .iter()
                .map(|old| {
                    let next = copy_check(old).focus_final(plan(2, 11)).unwrap();
                    assert_eq!(
                        next.plate_keys().unwrap(),
                        vec![[2000f64.to_bits(), 0, 0, 0, 0, 0, 0]; 2]
                    );
                    assert_eq!(next.ranking(), old.ranking());
                    assert_eq!(next.ranking().len(), 6);
                    next
                })
                .collect::<Vec<_>>();
            assert_eq!(focus[0].finalist_indices().collect::<Vec<_>>(), [0, 2, 6]);
            assert_eq!(focus[1].finalist_indices().collect::<Vec<_>>(), [0, 3, 5]);
            let (finals, unique, work) = GearCheck::confirm_aligned(focus, 2, 11, workers).unwrap();
            assert_eq!((unique, work), (2, 22));
            for (check, full) in finals.into_iter().zip(&all) {
                let ids = check.finalist_indices().collect::<Vec<_>>();
                let expected = full
                    .ranking()
                    .iter()
                    .filter(|r| ids.contains(&r.standing.index))
                    .copied()
                    .collect::<Vec<_>>();
                assert_eq!(check.ranking(), expected);
                assert_eq!(
                    (check.pick, check.seed(), check.reserved),
                    (full.pick, full.seed(), 21)
                );
                assert!(check.directly_close(3.3).unwrap());
                assert!(check.focus_final(plan(2, 11)).is_err());
            }
        }
    }
}

#[test]
fn generated_pair_margins_keep_anchors_and_only_live_challengers() {
    let build = build(117400);
    let rows = [1., 50., 20., 30., 2., 60., 80., 90.].map(item);
    let actor = base(&build);
    let cfg = Comparison {
        groups: 2,
        workers: 1,
        batch_size: 5,
        ..config(Branch::Thane)
    };
    let original = actor
        .screen_gear(&rows, 1, gear)
        .unwrap()
        .verify_paired(cfg, 2.)
        .unwrap()
        .confirm(4)
        .unwrap();
    let ids = original.finalist_indices().collect::<Vec<_>>();
    assert_eq!(ids, [0, 2, 4, 6, 7, 8]);
    assert_eq!(original.pick, Some(8));
    let mut state = 0x9a6e_5067_u32;
    let mut draw = || {
        state = state.wrapping_mul(1664525).wrapping_add(1013904223);
        state >> 8
    };
    let mut sizes = [0; 7];
    for _ in 0..4096 {
        let mut c = copy_check(&original);
        // Keep identifiers sparse and independent of the order of paired gaps.
        c.ranking.rotate_left(draw() as usize % 6);
        let leader = c.ranking[0].standing.index;
        let mut live = Vec::new();
        let mut gap = 0;
        for (i, r) in c.ranking.iter_mut().enumerate() {
            if i != 0 {
                gap += draw() % 18;
            }
            let se = if i == 0 { 0 } else { draw() % 20 };
            let near = 10 * gap <= 33 * se;
            if i != 0 && near {
                live.push(r.standing.index);
            }
            r.standing.contender = !near;
            let g = r.against_leader.as_mut().unwrap();
            g.leader = leader;
            g.delta_dps = -(gap as f64);
            g.standard_error = se as f64;
        }
        // Generate the pilot independently, with a different leader and
        // order possible. Only the second pass can trigger a final.
        c.pilot_gaps.rotate_left(draw() as usize % 6);
        let mut protected = Vec::new();
        let mut first_gap = 0;
        for (i, (id, lead, error)) in c.pilot_gaps.iter_mut().enumerate() {
            if i != 0 {
                first_gap += draw() % 30;
            }
            let se = if i == 0 { 0 } else { draw() % 16 };
            *lead = first_gap as f64;
            *error = se as f64;
            if 10 * first_gap <= 33 * se {
                protected.push(*id);
            }
        }
        let prior = c.ranking().to_vec();
        let result = c.focus_final(plan(2, 11));
        if live.is_empty() {
            assert!(result.is_err());
            sizes[0] += 1;
            continue;
        }
        let next = result.unwrap();
        live.extend(protected);
        live.extend([0, 8, leader]);
        live.sort_unstable();
        live.dedup();
        sizes[live.len()] += 1;
        assert_eq!(next.finalist_indices().collect::<Vec<_>>(), live);
        assert_eq!(next.ranking(), prior);
    }
    assert!(
        sizes[0] > 0 && sizes[2..].iter().all(|n| *n > 0),
        "{sizes:?}"
    );
}

#[test]
fn focus_rejects_reuse_unpaired_or_inconsistent_history() {
    let build = build(117400);
    let same = [item(25.); 5];
    let actor = Candidate {
        items: &same[0],
        ..base(&build)
    };
    let cfg = Comparison {
        groups: 2,
        workers: 1,
        batch_size: 5,
        ..config(Branch::Thane)
    };
    let screen = || actor.screen_gear(&same, 1, gear).unwrap();
    let start = screen().verify_paired(cfg, 2.).unwrap();
    let p = plan(2, 11);
    assert!(copy_check(&start).focus_final(p).is_err());
    assert!(copy_check(&start)
        .confirm(6)
        .unwrap()
        .focus_final(p)
        .is_err());
    assert!(screen()
        .verify(cfg, 2.)
        .unwrap()
        .confirm(4)
        .unwrap()
        .focus_final(p)
        .is_err());
    let refined = start.confirm(4).unwrap();
    let reject = |mut c: GearCheck<'_>, change: fn(&mut GearCheck<'_>)| {
        change(&mut c);
        assert!(c.focus_final(p).is_err());
    };
    reject(copy_check(&refined), |c| c.origin ^= 1);
    reject(copy_check(&refined), |c| c.config.seed ^= 1);
    reject(copy_check(&refined), |c| c.pilot = 3);
    reject(copy_check(&refined), |c| c.reserved += 1);
    reject(copy_check(&refined), |c| c.pick = None);
    reject(copy_check(&refined), |c| c.pilot_gaps = Box::default());
    reject(copy_check(&refined), |c| c.pilot_gaps[5].2 = f64::NAN);
    reject(copy_check(&refined), |c| c.ranking[5].against_leader = None);
    reject(copy_check(&refined), |c| {
        c.ranking[5].against_leader.as_mut().unwrap().leader = 1
    });
    reject(copy_check(&refined), |c| {
        c.ranking[5].against_leader.as_mut().unwrap().standard_error = f64::NAN
    });
    for other in [
        Plan::new(2, None).unwrap(),
        Plan::new(2, Some(11)).unwrap(),
        plan(3, 14),
    ] {
        assert!(copy_check(&refined).focus_final(other).is_err());
    }
    let pending = copy_check(&refined).focus_final(p).unwrap();
    assert_eq!(pending.finalist_indices().len(), 6);
    assert!(copy_check(&pending).focus_final(p).is_err());
    assert!(copy_check(&pending).confirm(11).is_err());
    assert!(
        GearCheck::confirm_many(vec![copy_check(&refined), copy_check(&pending)], 11, 1).is_err()
    );
    assert!(GearCheck::confirm_aligned(vec![copy_check(&pending)], 2, 12, 1).is_err());
    let (result, count, work) = GearCheck::confirm_aligned(vec![pending], 2, 11, 1).unwrap();
    assert_eq!((result[0].ranking().len(), count, work), (6, 1, 11));
}

#[test]
fn pilot_leader_and_boundary_survive_a_refinement_reversal_in_their_own_list() {
    let build = build(117400);
    let same = [item(25.); 5];
    let actor = Candidate {
        items: &same[0],
        ..base(&build)
    };
    let cfg = Comparison {
        groups: 2,
        workers: 1,
        batch_size: 5,
        ..config(Branch::Thane)
    };
    let initial = actor
        .screen_gear(&same, 1, gear)
        .unwrap()
        .verify_paired(cfg, 2.)
        .unwrap();
    assert_eq!(initial.pick, Some(1));
    let pilot = |order: [usize; 6]| {
        let mut c = copy_check(&initial);
        // IDs 0 and 1 are mandatory but separated in this look. One
        // challenger meets the boundary exactly, the next just misses.
        let leads = [0., 3.3, 3.3f64.next_up(), 6., 7., 8.];
        for (i, row) in c.ranking.iter_mut().enumerate() {
            row.standing.index = order[i];
            let g = row.against_leader.as_mut().unwrap();
            g.leader = order[0];
            g.delta_dps = -leads[i];
            g.standard_error = if i == 0 { 0. } else { 1. };
        }
        c
    };
    let a = pilot([2, 3, 4, 5, 0, 1]);
    let b = pilot([4, 2, 3, 5, 0, 1]);
    let mut invalid = copy_check(&a);
    invalid.ranking[5].against_leader.as_mut().unwrap().leader = 4;
    assert!(invalid.confirm(4).is_err());
    let solo = copy_check(&a).confirm(4).unwrap();
    let (mut both, _, _) = GearCheck::confirm_prefixes(vec![(a, 4), (b, 8)], 1).unwrap();
    both.push(solo);
    for (mut refined, excluded) in both.into_iter().zip([4, 3, 4]) {
        // The new leader and its only close challenger were both clear
        // losses in the pilot. Only the intersection of losses can leave.
        for (i, row) in refined.ranking.iter_mut().enumerate() {
            row.standing.index = [5, 0, 1, 2, 3, 4][i];
            let g = row.against_leader.as_mut().unwrap();
            g.leader = 5;
            g.delta_dps = -[0., 1., 5., 6., 7., 8.][i];
            g.standard_error = if i == 0 { 0. } else { 1. };
        }
        let pending = refined.focus_final(plan(2, 11)).unwrap();
        assert_eq!(
            pending.finalist_indices().collect::<Vec<_>>(),
            (0..6).filter(|id| *id != excluded).collect::<Vec<_>>()
        );
        assert!(pending.pilot_gaps.is_empty());
    }
}
