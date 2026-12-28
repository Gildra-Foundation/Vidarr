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
pub(super) fn build(extra: &[u32]) -> Fury {
    let ids = [112261, 112265, 112277, 117411]
        .into_iter()
        .chain(extra.iter().copied())
        .map(|id| (id, 1))
        .collect::<Vec<_>>();
    Fury::new(&ids).unwrap()
}
pub(super) fn candidate(b: &Fury) -> Candidate<'_> {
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
pub(super) fn model(b: &Fury) -> Horizon {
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
    for id in [117385, 136076, 112224] {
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
        let (r, last, _) = m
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

#[test]
fn one_bloodbath_crit_pays_rage_and_refreshes_the_matching_bleed_clock() {
    let m = model(&build(&[112281, 119139, 112271, 112270]));
    let mut c = m.initial(Rage::default());
    c.s.debt = m.phases[0].phases.up.strikes.ready_debt + 1500;
    let clock = m.clock(30_000_000).unwrap();
    // An old partial tick at t=1s is paid only if there is NO refresh.
    c.bleeds[1] = BleedClock::default().apply(3_000_000);
    let mut parent = c;
    let (first, [split, _]) = m.begin(&mut parent, clock).unwrap();
    assert_eq!(split.action, Some(Action::Bloodbath));
    let (active, _, _) = m.phases[0].phases.during(parent.s, parent.reck);
    let cold = active.cold.unwrap();
    let effects = active.effects(parent.s, split.action, None).unwrap();
    let old: f64 = effects
        .iter()
        .filter(|e| !e.blood_crit)
        .map(|e| {
            e.probability * cold.bleed.damage[usize::from(e.enrage > 1_000_000)] * 1e6
                / cold.bleed.period_us as f64
        })
        .sum();
    let mut edges = Vec::new();
    let (r, _, (full, _)) = m
        .resolve(&mut parent, clock, None, &mut edges, first, split)
        .unwrap();
    assert_eq!(parent.bleeds[1], BleedClock::default());
    assert_ne!(full, BleedClock::default());
    close(r.gushing, old);
    close(r.gushing_applications, active.strikes.bt_crit);
    let mut p = 0.;
    let mut eligible = 0.;
    let mut plain = None;
    for e in edges {
        let mut sample = c;
        let (pay, _) = m
            .row(
                &mut sample,
                clock,
                Some(p + 0.5 * e.probability),
                &mut vec![],
            )
            .unwrap();
        p += e.probability;
        let crit = e.rewards[crate::fury::rotation::Reward::Gushing as usize] > 0.;
        let generated = e.rewards[crate::fury::rotation::Reward::Generated as usize];
        if crit {
            eligible += e.probability;
            close(generated, plain.unwrap() + cold.rage.points());
        } else {
            plain = Some(generated);
        }
        close(pay.gushing, r.gushing);
        assert!(sample.s == e.next);
        assert_eq!(
            sample.bleeds[1],
            if crit { full } else { BleedClock::default() }
        );
    }
    close(p, 1.);
    close(eligible, r.gushing_applications);
}

#[test]
fn whirlwind_applies_rend_once_and_the_first_tick_reads_expiry_at_equality() {
    let m = model(&build(&[112281, 137472]));
    let mut c = m.initial(Rage::default());
    c.cooldown = 90_000_000;
    c.s.bt = 1500;
    c.s.debt = m.phases[0].phases.up.strikes.ready_debt + 1500;
    let clock = m.clock(30_000_000).unwrap();
    let law = m.slayer.as_ref().unwrap();
    let bleed = law.levels[0].rend.unwrap();
    let t = bleed.period_us;
    assert!(t > m.unit && t <= 2 * m.unit);
    let amount = |end| {
        let mut row = c;
        row.reck = end;
        let (start, _) = m.row(&mut row, clock, Some(0.5), &mut vec![]).unwrap();
        assert_eq!(start.rend_applications, 1.);
        assert_eq!(start.rend, 0.);
        let (tick, _) = m.row(&mut row, clock, Some(0.5), &mut vec![]).unwrap();
        tick.rend
    };
    close(amount(3 * t), bleed.damage[0]);
    close(amount(3 * t + 1), law.levels[1].rend.unwrap().damage[0]);
    assert!(amount(3 * t + 1) > amount(3 * t));
}

#[test]
fn bleed_contributions_agree_with_the_full_frontier_across_refreshes() {
    let b = build(&[112271, 112270, 137472]);
    let ms = [model(&b)];
    let time = 12_000_000;
    let exact = ms[0].exact(time, 200_000).unwrap();
    let s = Horizon::compare(&ms, time, 201, 4096, 4).unwrap().0[0];
    assert!(exact.gushing_dps > 0. && exact.rend_dps > 0.);
    assert!((s.dps - exact.dps).abs() < 5. * s.standard_error);
    assert!((s.gushing_dps - exact.gushing_dps).abs() < 0.2 * exact.gushing_dps);
    assert!((s.rend_dps - exact.rend_dps).abs() < 0.2 * exact.rend_dps);
}

#[test]
fn shared_rend_is_bit_exact_in_both_orders_and_never_shares_cold_steel() {
    let a = model(&build(&[112270, 112271, 112281, 119139, 112301, 117385]));
    let b = model(&build(&[
        112270, 112271, 112281, 119139, 112301, 117385, 137472,
    ]));
    let changed = model(&build(&[112270, 112281, 119139, 112301, 117385, 137472]));
    assert_eq!(a.share(&b), Some(1.));
    assert_eq!(b.share(&a), Some(1.));
    assert!(a.share(&changed).is_none());
    let mut both = [a, b];
    // Multiple partial cuts and enough Whirlwinds to earn Rend.
    let one = |m: &[Horizon]| Horizon::compare(m, 64_048_000, 41, 128, 2).unwrap().0;
    let plain = one(&both[..1])[0];
    let full = one(&both[1..])[0];
    assert!(full.rend_dps > 0.);
    assert_eq!(one(&both), [plain, full]);
    both.reverse();
    assert_eq!(one(&both), [full, plain]);
    close(full.dps - plain.dps, full.rend_dps);
    assert_eq!(full.gushing_dps, plain.gushing_dps);
}

#[test]
fn cyclone_only_scales_pairs_even_when_shared_with_rend_and_clipped() {
    let a = model(&build(&[112284, 112281, 117417, 112198, 117407]));
    let b = model(&build(&[
        112284, 112281, 117417, 112198, 117407, 117383, 137472,
    ]));
    let changed = model(&build(&[112284, 112281, 117417, 112198, 117383]));
    assert_eq!(a.share(&b), Some(1.));
    assert_eq!(b.share(&a), Some(1.));
    assert!(a.share(&changed).is_none());
    let mut both = [a, b];
    for duration in [2_300_000, 41_000_000] {
        let run = |m: &[Horizon]| Horizon::compare(m, duration, 501, 128, 2).unwrap().0;
        let plain = run(&both[..1])[0];
        let full = run(&both[1..])[0];
        assert_eq!(run(&both), [plain, full]);
        both.reverse();
        assert_eq!(run(&both), [full, plain]);
        both.reverse();
        close(full.bladestorm_dps, 1.2 * plain.bladestorm_dps);
        close(
            full.dps - plain.dps,
            full.rend_dps + 0.2 * plain.bladestorm_dps,
        );
        assert!(plain.bolt_dps > 0.);
        assert_eq!(full.bolt_dps, plain.bolt_dps);
        if duration == 2_300_000 {
            let exact = both.each_ref().map(|m| m.exact(duration, 50_000).unwrap());
            close(exact[1].bladestorm_dps, 1.2 * exact[0].bladestorm_dps);
            assert!(exact[1].final_interval_damage > exact[0].final_interval_damage);
            close(full.dps, exact[1].dps);
        }
    }
}
