use super::*;

// All 17 slots, four enchant groups, paired rings, owned and bare
// alternatives. Vary the pair to include duplicate exact and upgraded copies.
fn fixture() -> (Vec<f64>, Vec<Gear>) {
    let mut rows = vec![0.; FIELDS];
    for v in 1..=SLOTS {
        for effect in 0..=1 {
            let mut r = [0.; FIELDS];
            r[VARIANT] = v as f64;
            r[STOCK] = 1.;
            r[OWNED] = (effect == v % 2) as u8 as f64;
            r[ONE] = 10.;
            r[TWO] = 21.;
            r[ENCHANT] = effect as f64;
            r[PRODUCT] = (1 + v % 4) as f64;
            rows.extend(r);
        }
    }
    let mut gears = vec![];
    for bits in 0..1024 {
        let mut g: Gear = std::array::from_fn(|i| 2 * i + 1 + ((bits >> (i % 10)) & 1));
        if bits & 1 != 0 {
            g[11] = 21 + (g[11] - 1) % 2;
        }
        gears.push(g);
    }
    (rows, gears)
}

#[test]
#[ignore = "manual paired timing, run with --release --ignored --nocapture"]
fn enchant_prices() {
    use std::{hint::black_box, time::Instant};
    let (rows, gears) = fixture();
    let m = Market {
        shared: false,
        offers: &[],
        budget: 1000,
        rows: &rows,
        prices: &[2.; 4 * SLOTS],
        original: [0; SLOTS],
        domains: vec![],
    };
    let start = Instant::now();
    let mut sum = 0;
    for _ in 0..1024 {
        for g in &gears {
            sum += black_box(&m).price(black_box(g)).unwrap();
        }
    }
    println!("price {} {}", start.elapsed().as_secs_f64(), sum);
}

#[test]
fn colliding_variants_and_overwritten_copies() {
    // IDs 1 and 65 share a bucket. The first variant has an enchanted
    // owned copy, the second has a plain one. Both use the same scroll.
    let (mut rows, _) = fixture();
    for i in 1..=4 {
        let r = &mut rows[i * FIELDS..];
        r[VARIANT] = if i <= 2 { 1. } else { 65. };
        r[PRODUCT] = 1.;
    }
    let mut prices = [-1.; SLOTS];
    prices[..2].copy_from_slice(&[3., 7.]);
    let offers = [vec![(3, 10, 1, 200), (7, 11, 1, 200)]];
    let mut m = Market {
        shared: false,
        offers: &offers,
        budget: 0,
        rows: &rows,
        prices: &prices,
        original: [0; SLOTS],
        domains: vec![],
    };
    for mut n in 0..5usize.pow(4) {
        let mut g = [0; SLOTS];
        let mut counts = [0usize; 5];
        for pos in [0, 10, 11, 16] {
            g[pos] = n % 5;
            counts[g[pos]] += 1;
            n /= 5;
        }
        let [_, plain_a, ench_a, plain_b, ench_b] = counts;
        let buy_a = plain_a + ench_a.saturating_sub(1);
        let buy_b = (plain_b + ench_b).saturating_sub(1);
        let scrolls = ench_a.saturating_sub(1) + ench_b;
        let bill = if buy_a > 2 || buy_b > 2 || scrolls > 2 {
            None
        } else {
            let item = [0, 10, 21];
            Some(item[buy_a] + item[buy_b] + [0, 3, 10][scrolls])
        };
        for budget in [0, 3, 9, 10, 13, 20, 30, 31, 100] {
            m.budget = budget;
            let expected = bill.filter(|p| *p <= budget);
            assert_eq!(m.price(&g), expected, "{g:?} {budget}");
            let mut receipt = Payment::default();
            assert_eq!(m.settle(&g, Some(&mut receipt)), expected, "{g:?} {budget}");
            if expected.is_some() {
                assert_eq!(receipt.lines, [(10, 200, 1, 3), (11, 200, 1, 7)][..scrolls]);
            }
        }
    }
}
