mod piercing;
#[allow(dead_code)]
mod rng;
use piercing::{chance, tenths, Piercing};
use std::io::{self, BufRead};
fn main() {
    let mut cases = 0;
    for line in io::stdin().lock().lines() {
        let row = line.unwrap();
        let fields: Vec<_> = row.split('"').collect();
        let points: u64 = fields[0]
            .split_whitespace()
            .nth(1)
            .unwrap()
            .parse()
            .unwrap();
        let name = fields[1];
        let mut args = fields[2].split_whitespace();
        let tick = args.next().unwrap() == "true";
        let reference: Vec<f64> = args.map(|v| v.parse().unwrap()).collect();
        let [a, p0, p1, p2] = reference[..] else {
            panic!("Bad Go result")
        };
        let mut probe = Piercing::new(points, 683);
        let mut independent = rng::PyRandom::new(683 ^ 0x5350_454c_4c50);
        if a > 0.0 {
            assert_eq!(chance(points), a);
            for (bound, step) in [(p0, 1), (p0 + p1, 2)] {
                assert_eq!(tenths(a, f64::from_bits(bound.to_bits() - 1)), step - 1);
                assert_eq!(tenths(a, bound), step);
            }
        }
        let mut counts = [0; 3];
        for _ in 0..100_000 {
            let draw = independent.random();
            let step = if draw < p0 {
                0
            } else if draw < p0 + p1 {
                1
            } else {
                2
            };
            let got = probe
                .as_mut()
                .map_or(1.0, |p| p.multiplier(name, "fire", tick));
            assert_eq!(got, 1.0 + step as f64 / 10.0);
            counts[step] += 1;
        }
        if let Some(p) = probe {
            assert!(p.counts.unknown.is_none());
            if a == 0.0 {
                assert_eq!(p.counts.skipped, 100_000)
            } else {
                assert_eq!(p.counts.rolls, counts)
            }
        }
        println!("{points} {name:?} {tick} {a} {p0} {p1} {p2} {counts:?}");
        cases += 1;
    }
    assert_eq!(cases, 63);
    let mut p = Piercing::new(8, 42).unwrap();
    p.multiplier("unknown", "fire", false);
    assert!(p.counts.unknown.is_some());
    println!("PASS {cases} cases, 6300000 draws");
}
