//! Independent control for the streaming selector. Enumerate the complete
//! product of offers, including both equipped pieces, for each plain kit.
use retail_market::{
    catalog::{Catalog, Wearer},
    dbc,
    intake::{self, MAX_COPPER},
    levels,
};
use std::{
    collections::BTreeMap,
    io::{self, BufRead},
    path::Path,
};

type Stats = [u32; 6];
type Cart = (u64, u64, u64);
type OptionRow = (u64, u64, Stats);

fn main() {
    let path = Path::new("data");
    let db = dbc::load(path).unwrap();
    let levels = levels::load(path).unwrap();
    let kits: Vec<_> = io::stdin()
        .lock()
        .lines()
        .map(|line| {
            let line = line.unwrap();
            let mut cols = line.split(',');
            let name = cols.next().unwrap().to_owned();
            let level = cols.next().unwrap().parse::<u8>().unwrap();
            let mut next =
                || std::array::from_fn::<_, 6, _>(|_| cols.next().unwrap().parse::<u32>().unwrap());
            let (all, head, chest) = (next(), next(), next());
            assert_eq!(cols.next(), None);
            (name, level, all, head, chest)
        })
        .collect();
    assert_eq!(kits.len(), 6);
    for market in std::env::args().skip(1) {
        let (name, realm) = market.split_once('/').unwrap();
        let catalog = Catalog::load(
            Path::new("../../apps/web/tests/auction/completion/fixtures"),
            name,
        )
        .unwrap();
        for level in [81, 90] {
            let wearer = Wearer::for_identity("maghar_orc", level).unwrap();
            let input = intake::collect_for(
                &catalog,
                realm.parse().unwrap(),
                MAX_COPPER,
                &db,
                &levels,
                wearer,
                |_, _, _, _| {},
            )
            .unwrap();
            let [heads, chests] = input.slots.map(|rows| {
                rows.into_iter()
                    .map(|r| (r.price, r.lot, r.stats))
                    .collect::<Vec<OptionRow>>()
            });
            for (kit, lvl, stats, own_h, own_c) in &kits {
                if *lvl != level {
                    continue;
                }
                let mut entries = BTreeMap::<Stats, Cart>::new();
                let mut feasible = 0;
                for (p, h, a) in heads.iter().copied().chain([(0, 0, *own_h)]) {
                    for (q, c, b) in chests.iter().copied().chain([(0, 0, *own_c)]) {
                        if p + q > MAX_COPPER {
                            continue;
                        }
                        feasible += 1;
                        let total =
                            std::array::from_fn(|i| stats[i] - own_h[i] - own_c[i] + a[i] + b[i]);
                        let cart = (p + q, h, c);
                        let current = entries.entry(total).or_insert(cart);
                        *current = cart.min(*current);
                    }
                }
                let mut blocked: Vec<_> = entries
                    .iter()
                    .filter_map(|(totals, &cart)| {
                        let mut ratings: [u32; 4] = totals[2..].try_into().unwrap();
                        ratings.sort_unstable();
                        (ratings[1] == ratings[2]).then_some((cart, *totals))
                    })
                    .collect();
                blocked.sort_unstable();
                let ((_, h, c), [_, _, crit, haste, mastery, vers]) =
                    blocked.first().copied().unwrap_or_default();
                println!("{name},{realm},{kit},{level},{feasible},{},{},{h},{c},{crit},{haste},{mastery},{vers}",entries.len(),blocked.len());
            }
        }
    }
}
