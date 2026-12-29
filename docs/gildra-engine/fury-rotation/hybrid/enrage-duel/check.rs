//! Diagnostic only. Use a held-out market winner as the paired reference,
//! then recheck it with all five original purchases on a fresh stream.
use retail_formulas::fury::rotation::hybrid::{Comparison, Equipment, SlayerTiming};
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
use std::{
    env, fs,
    io::{self, Write},
    path::Path,
};

const CASES: [usize; 6] = [66, 103, 118, 2735, 34, 337];
const CAPTURE: &str = "eu-20261225-0622";
const REALM: u32 = 1403;
const BUDGET: u64 = 8_000_000;
const GROUPS: usize = 32_768;
const SEED: u64 = 66_473_299;

fn main() {
    let args: Vec<_> = env::args().skip(1).collect();
    let [data, fixtures, profile, num] = args.as_slice() else {
        panic!("DATA FIXTURES PROFILE WORKERS")
    };
    let workers: usize = num.parse().unwrap();
    let db = dbc::load(Path::new(data)).unwrap();
    let lev = levels::load(Path::new(data)).unwrap();
    let input = Request::parse(&fs::read_to_string(profile).unwrap(), false).unwrap();
    let wearer = input.wearer();
    let plan = Plan::for_equipment(
        &[(CAPTURE, REALM, BUDGET)],
        &[input.wearer()],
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
    let catalog = Catalog::load(Path::new(fixtures), CAPTURE).unwrap();
    let views = Prepared::load_many(&catalog, REALM, BUDGET, &db, &lev, &[wearer]).unwrap();
    let prepared = &views[0];
    let market = prepared.exhaustive_stat_only(&actor, workers).unwrap();
    let candidates = market.candidates();
    assert_eq!((market.unique, market.feasible), (2820, 7762));
    let carts = (0..market.unique)
        .map(|id| {
            let c = market.cart(id);
            (c.price, c.lots)
        })
        .collect::<Vec<_>>();
    let hash = |data: Vec<u8>| format!("{:x}", Sha256::digest(data));
    let mut priorities = Vec::new();
    for (i, cand) in candidates.iter().enumerate().skip(1) {
        let p = cand
            .build
            .enrage_priority(cand.race, cand.items, cand.full_plate, cand.weapons)
            .unwrap();
        priorities.push((i, p));
    }
    priorities.sort_by(|x, y| y.1.total_cmp(&x.1).then(x.0.cmp(&y.0)));
    let order: Vec<_> = priorities.iter().map(|(i, _)| *i).collect();
    assert_eq!(&order[..5], &CASES[1..]);
    assert_eq!(order[5], CASES[0]);
    // The existing screen accepts exactly five alternatives. Its static
    // priority only selects a secondary reference for paired statistics.
    let screen = candidates[CASES[0]]
        .screen_gear(&CASES[1..], workers, |&i| {
            let c = candidates[i];
            Ok(Equipment {
                items: c.items,
                full_plate: c.full_plate,
                weapons: c.weapons,
            })
        })
        .unwrap();
    let predictions = screen
        .predictions()
        .map(|(i, p)| (CASES[i], p))
        .collect::<Vec<_>>();
    assert_eq!(predictions.len(), 5);
    let gear = CASES.map(|i| {
        let cart = market.cart(i);
        let [s] = candidates[i].items else { panic!() };
        json!({
            "id":i, "price":cart.price, "lots":cart.lots,"priority":priorities.iter().find(|r|r.0==i).unwrap().1,
            "stats":[s.strength,s.armor,s.bonus_armor,
                     s.ratings[0],s.ratings[1],s.ratings[2],s.ratings[3]]
        })
    });
    println!(
        "{}",
        json!({
            "groups":GROUPS,"seed":SEED,"duration_us":120_000_000,
            "snapshot":CAPTURE,"realm":REALM,"budget":BUDGET,
            "unique":market.unique,"feasible":market.feasible,"order_sha256":hash(serde_json::to_vec(&order).unwrap()),
            "carts_sha256":hash(serde_json::to_vec(&carts).unwrap()),"profile":hash(fs::read(profile).unwrap()),
            "gear":gear,"fixed_subset":predictions,"digest":prepared.receipt().digest
        })
    );
    io::stdout().flush().unwrap();
    let config = Comparison {
        branch: actor.branch(),
        timing: SlayerTiming::M70,
        duration_us: 120_000_000,
        seed: SEED,
        groups: GROUPS,
        workers,
        batch_size: 32,
    };
    let check = screen.verify_paired(config, 2.).unwrap();
    let rows = check
        .ranking()
        .iter()
        .map(|row| {
            let standing = row.standing;
            let gap = row.against_leader.unwrap();
            let (pick, r) = row.against_pick.unwrap();
            json!({
                "id":CASES[standing.index],"dps":row.score.dps,"se":row.score.standard_error,
                "vs_66_pp":standing.gain_pct,"se_pp":standing.standard_error_pp,
                "pick":CASES[pick],"vs_pick_pp":r.percent,"pick_se_pp":r.standard_error_pp,
                "leader":CASES[gap.leader],"delta_dps":gap.delta_dps,"se_dps":gap.standard_error
            })
        })
        .collect::<Vec<_>>();
    println!(
        "{}",
        json!({"rows":rows,"unresolved":check.directly_close(3.3).unwrap()})
    );
}
