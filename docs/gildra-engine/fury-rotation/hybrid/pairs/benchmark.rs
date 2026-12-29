#[path = "../../../../../standalone/retail-formulas/selection/pairs.rs"]
mod pairs;
use pairs::{disjoint, Cart, Offer};
use std::collections::BTreeMap;
fn main() {
    let args: Vec<_> = std::env::args().collect();
    let n: u32 = args[2].parse().unwrap();
    let make = |slot| {
        (0..n)
            .rev()
            .map(|k| {
                let mut stats = [0; 6];
                stats[slot] = k;
                Offer {
                    lot: u64::from(n * slot as u32 + k + 1),
                    stats,
                    price: 1,
                }
            })
            .collect::<Vec<_>>()
    };
    let (a, b) = (make(0), make(1));
    let mut count = 0u64;
    let mut check = |stats: [u64; 6], cart: Cart| {
        let (x, y) = (count / u64::from(n), count % u64::from(n));
        assert_eq!(stats, [x, y, 0, 0, 0, 0]);
        assert_eq!(
            cart,
            Cart {
                price: 2,
                lots: [x + 1, y + u64::from(n) + 1]
            }
        );
        count += 1;
    };
    if args[1] == "map" {
        let mut map = BTreeMap::<[u32; 6], Cart>::new();
        for x in &a {
            for y in &b {
                if y.price > 2 - x.price {
                    continue;
                }
                let stats = std::array::from_fn(|i| x.stats[i].checked_add(y.stats[i]).unwrap());
                let cart = Cart {
                    price: x.price + y.price,
                    lots: [x.lot, y.lot],
                };
                map.entry(stats)
                    .and_modify(|v| *v = cart.min(*v))
                    .or_insert(cart);
            }
        }
        for (stats, cart) in map {
            check(stats.map(u64::from), cart);
        }
    } else {
        assert_eq!(args[1], "stream");
        for row in disjoint(&a, &b, 2) {
            assert_eq!(row.count, 1);
            check(row.stats, row.cheapest);
        }
    }
    assert_eq!(count, u64::from(n).pow(2));
    let status = std::fs::read_to_string("/proc/self/status").unwrap();
    let rss = status
        .lines()
        .find(|row| row.starts_with("VmHWM:"))
        .unwrap();
    println!("{count},{}", rss.split_whitespace().nth(1).unwrap());
}
