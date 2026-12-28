use super::{tests::model, *};

fn close(a: f64, b: f64) {
    assert!((a - b).abs() <= 1e-10 * b.abs().max(1.), "{a} vs {b}");
}

#[test]
fn brutal_grants_only_after_the_final_pair() {
    let h = model(&[112284, 123409]);
    let v = h
        .variable
        .as_ref()
        .unwrap()
        .view(&h, Health::new(1_000_000).unwrap())
        .unwrap();
    assert_eq!(v.slayer.brutal.extra, 0.5);
    for (us, expected) in [(1_000_001, 0), (1_000_000, 30_000_000)] {
        let mut x = Point {
            hands: [9_000_000; 2],
            ..Point::default()
        };
        x.spin.remaining = us * 3;
        x.spin.tick = 3_000_000;
        let mut mass = 0.;
        v.row(x, &mut None, |y, p, r| {
            assert_eq!(r.bladestorm_ticks, 1.);
            assert_eq!(y.brutal, expected);
            mass += p;
            Ok(())
        })
        .unwrap();
        close(mass, 1.);
    }
}

#[test]
fn brutal_checks_each_landing_and_the_previous_pair_can_consume_it() {
    let h = model(&[123409]);
    let v = h
        .variable
        .as_ref()
        .unwrap()
        .view(&h, Health::new(900_000).unwrap())
        .unwrap();
    let mut x = Point {
        hands: [5_000_000; 2],
        ..Point::default()
    };
    x.queued = Some(Action::Rampage);
    x.s.rage = v.model(&x).cost;
    x.s.enrage = 4_000_000;
    let m = v.model(&x);
    let [a, b, c, d] = m.rampage.damage.map(|n| n * m.physical);
    for (brutal, tail, expected) in [
        (0, 0, 0.),
        (900_000, 0, a),
        (900_001, 0, a + b),
        (2_700_000, 0, a + b),
        (30_000_000, 0, a + b + c + d),
        (30_000_000, 300_000, a + c + d),
    ] {
        let mut mass = 0.;
        v.row(Point { brutal, tail, ..x }, &mut None, |y, p, r| {
            assert_eq!(r.rampages, 1.);
            assert_eq!(y.brutal, 0);
            close(r.brutal, expected);
            close(r.final_brutal, expected);
            mass += p;
            Ok(())
        })
        .unwrap();
        close(mass, 1.);
    }
}
