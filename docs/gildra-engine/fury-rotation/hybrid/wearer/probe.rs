// Single-process payload accounting for the shared catalog and real auctions.
use retail_market::catalog::{Catalog, Decision, Wearer};
use std::{
    alloc::{GlobalAlloc, Layout, System},
    collections::hash_map::DefaultHasher,
    hash::{Hash, Hasher},
    path::Path,
    sync::atomic::{AtomicUsize, Ordering::SeqCst},
};

include!(env!("VIDARR_METER"));

#[derive(Default)]
struct Count {
    hash: DefaultHasher,
    accepted: usize,
    race: usize,
    faction: usize,
}

impl Count {
    fn record(&mut self, lot: u64, d: Decision) {
        lot.hash(&mut self.hash);
        d.map(|r| (r.kind, r.slots, r.limited, r.set))
            .hash(&mut self.hash);
        match d {
            Ok(_) => self.accepted += 1,
            Err("race") => self.race += 1,
            Err("faction") => self.faction += 1,
            Err(_) => (),
        }
    }
}

fn main() {
    let args: Vec<_> = std::env::args().skip(1).collect();
    let shared = args[0] == "shared";
    let root = Path::new("../../apps/web/tests/auction/completion/fixtures");
    let mut previous = None;
    const BUDGET: u64 = 12_500_000;
    println!("capture,realm,wearer,rows,accepted,race,faction,lot_digest");
    for job in &args[1..] {
        let (name, realm) = job.split_once('/').unwrap();
        let realm = realm.parse().unwrap();
        if previous.as_ref().is_none_or(|(key, _)| *key != name) {
            drop(previous.take());
            let start = begin();
            let catalog = Catalog::load(root, name).unwrap();
            let (peak, retained) = end(start);
            assert!(retained <= 2 << 20);
            eprintln!("{name},{peak},{retained}");
            previous = Some((name, catalog));
        }
        let catalog = &previous.as_ref().unwrap().1;
        let mut counts: [Count; 3] = Default::default();
        let mut rows = None;
        if shared {
            let (info, _) = catalog
                .collect_all(realm, BUDGET, (), |_, a, rules| {
                    for (s, r) in counts.iter_mut().zip(rules) {
                        s.record(a.id, r);
                    }
                })
                .unwrap();
            rows = Some(info.rows);
        } else {
            for w in Wearer::ALL {
                let (info, _) = catalog
                    .collect_for(w, realm, BUDGET, (), |_, a, r| {
                        counts[w.index()].record(a.id, r);
                    })
                    .unwrap();
                assert_eq!(*rows.get_or_insert(info.rows), info.rows);
            }
        }
        for (wearer, c) in Wearer::ALL.into_iter().zip(counts) {
            println!(
                "{name},{realm},{wearer:?},{},{},{},{},{:016x}",
                rows.unwrap(),
                c.accepted,
                c.race,
                c.faction,
                c.hash.finish()
            );
        }
    }
}
