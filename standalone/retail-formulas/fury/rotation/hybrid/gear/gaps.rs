use super::{
    tests::{base, config, gear},
    *,
};
use crate::fury::{priority::Branch, Fury};

#[test]
fn paired_rows_follow_actual_leader_and_keep_original_slot_ids() {
    let build = Fury::new(&[(112261, 1), (112265, 1), (112277, 1), (117400, 1)]).unwrap();
    let items = [0., 15., 0., 80., 90., 1., 44., 13.].map(|strength| {
        [ItemStats {
            strength,
            ..Default::default()
        }]
    });
    let equipped = Candidate {
        items: &items[1],
        ..base(&build)
    };
    let cfg = Comparison {
        groups: 8,
        batch_size: 5,
        workers: 2,
        ..config(Branch::Thane)
    };
    let screen = || equipped.screen_gear(&items, 1, gear).unwrap();
    let mut check = screen().verify_paired(cfg, 2.).unwrap();
    for groups in [8, 16] {
        if groups != 8 {
            check = check.confirm_with_workers(groups, 1).unwrap();
        }
        let rows = check.ranking();
        let best = rows[0];
        assert_eq!(best.standing.index, 5);
        for row in rows {
            let g = row.against_leader.unwrap();
            assert_eq!(g.leader, best.standing.index);
            assert_eq!(g.delta_dps, row.score.dps - best.score.dps);
            assert!(g.standard_error.is_finite() && g.standard_error >= 0.);
            assert_eq!(
                g.standard_error == 0.,
                row.standing.index == best.standing.index
            );
        }
        let edge = rows
            .iter()
            .skip(1)
            .map(|r| r.against_leader.unwrap())
            .map(|g| -g.delta_dps / g.standard_error)
            .reduce(f64::min)
            .unwrap();
        assert!(!check.directly_close(edge * 0.99).unwrap());
        assert!(check.directly_close(edge * 1.01).unwrap());
    }
    for width in [-1., f64::NAN, f64::INFINITY] {
        assert!(check.directly_close(width).is_err());
    }
    // A very large finite width is valid until the product overflows.
    check.ranking[1]
        .against_leader
        .as_mut()
        .unwrap()
        .standard_error = 2.;
    assert!(check.directly_close(f64::MAX).is_err());
    let plain = screen().verify(cfg, 2.).unwrap();
    assert!(plain.directly_close(2.).is_err());
    let options = [items[1]; 5];
    let duplicate = equipped
        .screen_gear(&options, 1, gear)
        .unwrap()
        .verify_paired(cfg, 2.)
        .unwrap();
    assert_eq!(duplicate.ranking()[0].standing.index, 0);
    assert!(duplicate.directly_close(0.).unwrap());
    for r in duplicate.ranking() {
        let g = r.against_leader.unwrap();
        assert_eq!((g.leader, g.delta_dps, g.standard_error), (0, 0., 0.));
    }
}

#[test]
fn displaced_pick_never_supplies_the_new_leaders_error() {
    let build = Fury::new(&[(112261, 1), (112265, 1), (112277, 1), (117411, 1)]).unwrap();
    let items = [100., 85., 65., 82.].map(|strength| {
        [ItemStats {
            strength,
            ..Default::default()
        }]
    });
    let actor = Candidate {
        items: &items[0],
        ..base(&build)
    };
    let cfg = Comparison {
        groups: 6,
        workers: 2,
        batch_size: 5,
        ..config(Branch::Slayer)
    };
    let screen = |choices| actor.screen_gear(choices, 1, gear).unwrap();
    let (a, _) =
        GearScreen::verify_many(vec![screen(&items[2..]), screen(&items[1..])], cfg, 2.).unwrap();
    let single = screen(&items[1..])
        .verify_paired(Comparison { workers: 1, ..cfg }, 2.)
        .unwrap();
    assert_eq!(a[1].ranking(), single.ranking());
    for r in a[1].ranking() {
        assert_eq!(r.against_pick.unwrap().0, 1);
        let g = r.against_leader.unwrap();
        assert_eq!(g.leader, 0);
        if r.standing.index != 0 {
            assert!(g.delta_dps < 0. && g.standard_error > 0.);
            // Common timing and pure strength change imply proportional
            // outcomes. Also check the absolute SE on an isolated pair.
            let j = r.standing.index;
            let alone = screen(&items[j..j + 1]).verify_paired(cfg, 2.).unwrap();
            assert_eq!(g, alone.ranking()[1].against_leader.unwrap());
        }
    }
}
