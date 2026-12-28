use super::super::*;
use crate::{
    armor::Armor,
    critical::CriticalDamage,
    fury::{
        execute::{ExecuteState, ExecutionerProc},
        rotation::{Resolution, Weapon},
        Fury,
    },
};

const WEAPON: Weapon = Weapon {
    min: 300.,
    max: 420.,
    speed: 3.6,
    dps: 100.,
};
fn build(extra: &[u32]) -> Fury {
    let ids = [112261, 112265, 112277, 117411]
        .into_iter()
        .chain(extra.iter().copied())
        .map(|id| (id, 1))
        .collect::<Vec<_>>();
    Fury::new(&ids).unwrap()
}
fn candidate(b: &Fury) -> Candidate<'_> {
    Candidate {
        build: b,
        race: "pandaren",
        items: &[],
        full_plate: false,
        weapons: [&WEAPON; 2],
        target: Armor::RAID_90.into(),
        resolution: Resolution {
            rage: Grid::Exact,
            weapon_bins: 1,
        },
    }
}
fn model(b: &Fury) -> Horizon {
    Horizon::prepare_slayer_pull(&[candidate(b)], Pull::default(), 1)
        .unwrap()
        .pop()
        .unwrap()
}
fn close(a: f64, b: f64) {
    assert!((a - b).abs() <= 1e-9 * b.abs().max(1.), "{a} vs {b}");
}

#[test]
fn blockers_are_local_to_the_solver_and_unmodeled_mechanics_fail_closed() {
    let b = build(&[112281, 119139, 134032, 136451, 136735, 112301, 117385]);
    assert!(b
        .unsupported_rotation_talents(Branch::Slayer)
        .any(|id| id == 112281));
    assert!(Horizon::prepare_pull(&[candidate(&b)], Pull::default(), 1).is_err());
    let _ = model(&b);
    let no_list = Fury::new(&[(112261, 1), (112265, 1), (112277, 1)]).unwrap();
    assert!(Horizon::prepare_slayer_pull(&[candidate(&no_list)], Pull::default(), 1).is_err());
    for id in [117385, 112284, 117406, 112271, 137472, 112224] {
        let b = build(&[id]);
        assert!(
            matches!(Horizon::prepare_slayer_pull(&[candidate(&b)],Pull::default(),1),
            Err(Failure::UnsupportedTalent(i)) if i==id),
            "{id}"
        );
    }
}

#[test]
fn rampage_fourth_hit_is_cut_at_the_exact_boundary_and_uses_its_own_buffs() {
    let b = build(&[112281, 112301, 117385, 137004]);
    let m = model(&b);
    let law = m.slayer.as_ref().unwrap();
    let mut c = m.initial(Rage::from_points(100.).unwrap());
    // Avoid a fresh cast. Make Recklessness expire exactly at the proc.
    c.cooldown = 30_000_000;
    c.reck = 3 * law.rampage_us;
    let price = |left, us| {
        let mut row = c;
        row.reck = left;
        let (r, done) = m
            .row(&mut row, m.clock(us).unwrap(), Some(0.5), &mut vec![])
            .unwrap();
        assert!(done && r.rampages == 1.);
        r
    };
    let t = law.rampage_us;
    let before = price(3 * t, t - 1);
    let at = price(3 * t, t);
    let after = price(3 * t + 1, t);
    assert_eq!(before.slayer_hits, 0.);
    let table = &m.phases[0];
    let phases = &table.phases;
    let frame = table
        .stacks
        .as_ref()
        .unwrap()
        .frame(phases, c.mark, false, Some(Action::Rampage))
        .unwrap();
    let level = usize::from(frame.window.count(3 * t));
    for (r, active) in [(at, 0), (after, 1)] {
        let term = law.levels[2 * level + active].strike[1];
        close(r.slayer_hits, term.constant);
        close(r.slayer, term.damage * term.constant * phases.up.physical);
        close(r.final_damage, r.damage);
    }
    assert!(after.slayer > at.slayer && at.damage > before.damage);
}

#[test]
fn same_draw_drives_the_third_strike_stack_grant_and_cooldown_reset() {
    let m = model(&build(&[112301, 117385]));
    let law = m.slayer.as_ref().unwrap();
    let mut c = m.initial(Rage::default());
    c.s.execute = 5000;
    for _ in 0..2 {
        c.tracker = law.split(c.tracker, Action::Bloodthirst).unwrap()[1].next;
    }
    let clock = m.clock(20_000_000).unwrap();
    let (first, [miss, hit]) = m.begin(&mut c, clock).unwrap();
    assert_eq!(hit.action, Some(Action::RagingBlow));
    assert!(hit.grants_on_hit && hit.chance > 0. && hit.chance < 1.);
    for (branch, draw, n) in [(miss, 0., 0), (hit, 1. - hit.chance / 2., 1)] {
        let mut exact = c;
        let mut edges = Vec::new();
        let (r, last) = m
            .resolve(&mut exact, clock, None, &mut edges, first, branch)
            .unwrap();
        assert!(!last && !edges.is_empty());
        assert!(edges
            .iter()
            .all(|e| e.next.sd.stacks == n && (e.next.execute == 0) == (n == 1)));
        assert_eq!(exact.tracker.count(), 2 + n);
        let mut sampled = c;
        let (s, _) = m.row(&mut sampled, clock, Some(draw), &mut vec![]).unwrap();
        assert_eq!(sampled.tracker, exact.tracker);
        assert!(edges.iter().any(|e| e.next == sampled.s));
        close(s.damage, r.damage);
        close(s.demise_grants, hit.chance);
        close(s.slayer_hits, hit.chance);
    }
}

#[test]
fn execute_bonus_equals_the_two_hand_difference_once_even_on_terminal_rows() {
    let b = build(&[112281, 117381, 117398, 136075]);
    let m = model(&b);
    let stats = b.precombat("pandaren", &[], false).unwrap();
    let law = m.slayer.as_ref().unwrap();
    let mut c = m.initial(Rage::from_points(40.).unwrap());
    let clock = m.clock(10_000_000).unwrap();
    c.elapsed = 27_000_000;
    c.cooldown = 90_000_000;
    c.reck = 6_000_000;
    c.tracker = law.split(c.tracker, Action::Bloodthirst).unwrap()[1].next;
    let attack = |executioner, proc| {
        b.execute_with_proc(
            &stats,
            [WEAPON.dps; 2],
            CriticalDamage::default(),
            ExecuteState {
                executioner,
                recklessness: true,
                ..Default::default()
            },
            proc,
        )
        .unwrap()
        .expected_damage()
    };
    let (r, last) = m.row(&mut c, clock, Some(0.4), &mut vec![]).unwrap();
    assert!(last && r.executes == 1.);
    let p = r.slayer_hits;
    let extra = attack(1, ExecutionerProc::None) * (1. - p)
        + attack(1, ExecutionerProc::Immediate) * p
        - attack(0, ExecutionerProc::None);
    assert!(extra > 0.);
    close(r.executioner, extra * m.phases[0].phases.up.physical);
}

#[test]
fn short_control_matches_full_propagation_and_is_thread_invariant() {
    let b = build(&[112281, 119139, 112301, 117385, 136451, 136735, 134032]);
    let ms = [model(&b)];
    let us = 6_000_000;
    let exact = ms[0].exact(us, 100_000).unwrap();
    let sample = |n| Horizon::compare(&ms, us, 431, 1024, n).unwrap().0[0];
    let a = sample(1);
    assert_eq!(a, sample(4));
    assert!((a.dps - exact.dps).abs() < 4. * a.standard_error);
    assert!(exact.slayer_dps > 0. && exact.lightning_dps == 0.);
    assert!(matches!(
        ms[0].exact(us, 2),
        Err(Failure::Chain(markov::Error::TooManyStates))
    ));
}
