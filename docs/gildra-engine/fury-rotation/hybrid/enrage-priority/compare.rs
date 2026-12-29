//! Order every cart from raw inputs. No prior results or sampled scores are read.
use retail_formulas::fury::rotation::hybrid::Candidate;
use retail_market::{
    catalog::Catalog,
    dbc,
    equipment::{self, Request},
    levels,
    prepared::Prepared,
    reservations::Plan,
};
use serde_json::json;
use sha2::{Digest, Sha256};
use std::{env, fs, hint::black_box, path::Path, time::Instant};

fn main() {
    let args: Vec<_> = env::args().skip(1).collect();
    let [data, fixtures, manifest, method, workers, passes] = args.as_slice() else {
        panic!("DATA FIXTURES MANIFEST METHOD WORKERS PASSES")
    };
    let workers: usize = workers.parse().unwrap();
    let passes: usize = passes.parse().unwrap();
    assert!(passes > 0);
    let db = dbc::load(Path::new(data)).unwrap();
    let lev = levels::load(Path::new(data)).unwrap();
    let mut nanos = 0;
    for case in fs::read_to_string(manifest).unwrap().lines() {
        let (job, profile) = case.split_once('\t').unwrap();
        let fields = job.split('/').collect::<Vec<_>>();
        let [snapshot, realm, budget] = fields.as_slice() else {
            panic!()
        };
        let realm = realm.parse().unwrap();
        let budget = budget.parse().unwrap();
        let text = fs::read_to_string(profile).unwrap();
        let input = Request::parse(&text, false).unwrap();
        let wearer = input.wearer();
        let plan = Plan::for_equipment(
            &[(*snapshot, realm, budget)],
            &[wearer],
            &[input.changed()],
            true,
            workers,
            192 << 20,
        )
        .unwrap();
        let mut actors =
            equipment::resolve_all(vec![input], Path::new(fixtures), &db, &lev, &plan).unwrap();
        let actor = actors.pop().unwrap().actor;
        assert!(actor.excluded_omnium().is_empty());
        let catalog = Catalog::load(Path::new(fixtures), snapshot).unwrap();
        let prepared = Prepared::load_many(&catalog, realm, budget, &db, &lev, &[wearer]).unwrap();
        let market = prepared[0].exhaustive_stat_only(&actor, workers).unwrap();
        let candidates = market.candidates();
        assert_eq!(market.unique, candidates.len());
        let priority = || {
            match method.as_str() {
                "fixed" => Candidate::static_priorities(black_box(&candidates), workers),
                "chain" => Candidate::enrage_priorities(black_box(&candidates), workers),
                _ => panic!("unknown method"),
            }
            .unwrap()
        };
        let scores = priority();
        assert_eq!(scores.len(), market.unique);
        assert!(scores.iter().all(|v| v.is_finite() && *v > 0.));
        for _ in 0..passes {
            let start = Instant::now();
            let check = black_box(priority());
            nanos += start.elapsed().as_nanos();
            assert_eq!(scores, check);
        }
        let mut ids = (1..scores.len()).collect::<Vec<_>>();
        ids.sort_by(|&i, &j| scores[j].total_cmp(&scores[i]).then(i.cmp(&j)));
        let carts = (0..scores.len())
            .map(|i| {
                let c = market.cart(i);
                (c.price, c.lots)
            })
            .collect::<Vec<_>>();
        println!(
            "{}",
            json!({
                "job":job, "profile":format!("{:x}", Sha256::digest(text.as_bytes())),
                "digest":prepared[0].receipt().digest, "feasible":market.feasible,
                "carts":carts, "scores":scores, "order":ids
            })
        );
    }
    println!("{nanos}");
}
