//! Stream retail_search.market_projection rows. Time only primary stat math.
use retail_formulas::hybrid::{ItemAttributes, NativeConversion};
use std::hint::black_box;
use std::io::{self, BufRead};
use std::time::{Duration, Instant};

fn main() {
    let mut items = Vec::with_capacity(4096);
    let mut projected = Vec::with_capacity(4096);
    let mut profile = None;
    let mut count = 0usize;
    let mut mismatches = 0usize;
    let mut elapsed = Duration::ZERO;
    let mut batches = 0;
    let mut measure = |items: &[ItemAttributes], conversion: NativeConversion| {
        if items.is_empty() {
            return;
        }
        batches += 1;
        projected.resize(items.len(), [0u32; 3]);
        let start = Instant::now();
        for _ in 0..128 {
            for (slot, item) in projected.iter_mut().zip(black_box(items)) {
                *slot = conversion.project(*item).expect("attribute overflow");
            }
            black_box(&projected);
        }
        elapsed += start.elapsed();
    };
    let mut line = String::new();
    let mut input = io::stdin().lock();
    loop {
        line.clear();
        if input.read_line(&mut line).unwrap() == 0 {
            break;
        }
        let mut fields = line.split_whitespace();
        let spec = fields.next().unwrap().parse::<u16>().unwrap();
        let source = fields.next().unwrap();
        let key = fields.next().unwrap();
        let slot = fields.next().unwrap();
        let conversion = match profile {
            Some((id, old)) if id == spec && items.len() < 4096 => old,
            _ => {
                if let Some((_, old)) = profile {
                    measure(&items, old);
                    items.clear();
                }
                let c = NativeConversion::for_spec(spec).unwrap();
                profile = Some((spec, c));
                c
            }
        };
        let mut read = || fields.next().unwrap().parse::<u32>().unwrap();
        let item = ItemAttributes {
            fixed: std::array::from_fn(|_| read()),
            hybrid: std::array::from_fn(|_| read()),
        };
        let expected: [u32; 3] = std::array::from_fn(|_| read());
        let item = match fields.next() {
            None => item,
            Some(id) => item
                .with_simc_socket_bonus(id.parse().unwrap())
                .expect("unverified socket bonus"),
        };
        assert!(fields.next().is_none());
        let actual = conversion.project(item).expect("attribute overflow");
        if expected != actual {
            println!("{source} {key} {slot} {actual:?} {expected:?}");
            mismatches += 1;
        }
        items.push(item);
        count += 1;
    }
    measure(&items, profile.expect("no rows").1);
    eprintln!(
        "rows={count} mismatches={mismatches} batches={batches} mean_us={:.2}",
        elapsed.as_secs_f64() * 1e6 / 128.
    );
}
