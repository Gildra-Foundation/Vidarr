//! A queue already waiting for the last charge retains its own deadline.
use super::super::{
    tests::{model, thane},
    Health, SlayerTiming,
};
use super::*;

fn pending(v: &View<'_>, action: Action) -> (Point, u64) {
    let mut x = Point {
        queued: Some(action),
        last_charge: true,
        hands: [99 * MS, 500 * MS],
        ..Default::default()
    };
    let law = v.law;
    let cutoff = law
        .timing
        .ready_debt(v.model(&x).strikes.ready_debt, law.recharge, law.speed(&x));
    assert!(cutoff >= MS);
    x.s.debt = cutoff + 99 * MS;
    (x, cutoff)
}

#[test]
fn white_contact_at_recharge_cannot_advance_a_queued_blow_past_the_rampage_tail() {
    for mut h in [model(&[112259]), thane(&[112259])] {
        h.set_slayer_timing(SlayerTiming::M70).unwrap();
        let v = h
            .variable
            .as_ref()
            .unwrap()
            .view(&h, Health::new(4_000_000).unwrap())
            .unwrap();
        for tail in [100, 124] {
            let (mut x, _) = pending(&v, Action::RagingBlow);
            x.tail = tail * MS;
            assert_eq!(v.pending_delay(&x), 100 * MS);
            let mut mass = 0.;
            v.row(x, &mut None, |y, p, _| {
                assert_eq!(y.elapsed, 100 * MS);
                assert_eq!(y.tail, (tail - 100) * MS);
                assert_eq!(y.queued, x.queued);
                assert_eq!(v.pending_delay(&y), 0);
                mass += p;
                Ok(())
            })
            .unwrap();
            assert!((mass - 1.).abs() < 1e-12);
        }
    }
}

#[test]
fn splitting_the_wait_cannot_change_its_deadline_or_defer_a_new_cast() {
    let mut h = model(&[112259]);
    h.set_slayer_timing(SlayerTiming::M70).unwrap();
    let v = h
        .variable
        .as_ref()
        .unwrap()
        .view(&h, Health::new(4_000_000).unwrap())
        .unwrap();
    for a in [Action::RagingBlow, Action::CrushingBlow] {
        let (mut x, cutoff) = pending(&v, a);
        let speed = v.law.speed(&x);
        for ms in 1..250 {
            let ready = ms * MS;
            for part in [
                0,
                ready - 1,
                ready,
                ready + 1,
                ready + MS / 2,
                ready + MS - 1,
                ready + MS,
                ready + 2 * MS,
            ] {
                x.s.debt = cutoff + ready - part;
                for last in [true, false] {
                    x.last_charge = last;
                    let nominal = ready + u64::from(last) * MS;
                    let wait = nominal.saturating_sub(part);
                    x.queued = Some(a);
                    assert_eq!(v.pending_delay(&x), wait);
                    if wait > 0 {
                        let mut y = x;
                        assert_eq!(
                            v.decide(&mut y, &mut Reward::default()).unwrap(),
                            (None, wait)
                        );
                        assert_eq!(y.queued, Some(a));
                    }
                    x.queued = None;
                    assert_eq!(v.blow_delay(&x, speed), if part < ready { wait } else { 0 });
                }
            }
        }
    }
}

#[test]
fn haste_before_recharge_reschedules_the_queue_and_clears_the_extra_millisecond() {
    let mut h = model(&[112259, 112275]);
    h.set_slayer_timing(SlayerTiming::M70).unwrap();
    let law = h.variable.as_ref().unwrap();
    let v = law.view(&h, Health::new(4_000_000).unwrap()).unwrap();
    let (mut x, _) = pending(&v, Action::RagingBlow);
    let old = law.speed(&x);
    law.speed
        .grant(&mut x.speed, super::super::Trigger::FourthRampageHit)
        .unwrap();
    law.rescale(&mut x, old).unwrap();
    let ratio = law.speed(&x).attack_haste / old.attack_haste;
    assert!(ratio < 1.);
    assert!(!x.last_charge);
    assert_eq!(v.pending_delay(&x), (99. * ratio) as u64 * MS);
}
