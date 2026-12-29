//! Diagnostic only. Use a held-out market winner as the paired reference,
//! then recheck it with all five original purchases on a fresh stream.
//! The optional duel uses a separate seed for the predeclared pair only.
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
use std::{
    env, fs,
    io::{self, Write},
    path::Path,
};

#[cfg(duel)]
const CASES: [usize; 2] = [93, 106];
#[cfg(not(duel))]
const CASES: [usize; 6] = [93, 106, 104, 91, 105, 92];
const CAPTURE: &str = "eu-20261224";
const REALM: u32 = 1925;
const BUDGET: u64 = 12_500_000;
#[cfg(duel)]
const GROUPS: usize = 262_144;
#[cfg(duel)]
const SEED: u64 = 19_351_703;
#[cfg(not(duel))]
const GROUPS: usize = 65_536;
#[cfg(not(duel))]
const SEED: u64 = 41_691_721;

fn main() {
    let args: Vec<_> = env::args().skip(1).collect();
    let [data, fixtures, profile, num] = args.as_slice() else {
        panic!("DATA FIXTURES PROFILE WORKERS")
    };
    let workers: usize = num.parse().unwrap();
    let db = dbc::load(Path::new(data)).unwrap();
    let lev = levels::load(Path::new(data)).unwrap();
    let input = Request::parse(&fs::read_to_string(profile).unwrap(), false).unwrap();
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
    let prepared = Prepared::load(&catalog, REALM, BUDGET, &db, &lev).unwrap();
    let market = prepared.exhaustive_stat_only(&actor, workers).unwrap();
    let candidates = market.candidates();
    assert_eq!(market.unique, 128);
    let mut priorities = Vec::new();
    for (i, cand) in candidates.iter().enumerate().skip(1) {
        let p = cand
            .build
            .static_priority(cand.race, cand.items, cand.full_plate, cand.weapons)
            .unwrap();
        priorities.push((i, p));
    }
    priorities.sort_by(|x, y| y.1.total_cmp(&x.1).then(x.0.cmp(&y.0)));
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
    #[cfg(duel)]
    assert_eq!(priorities[3..4], predictions[..]);
    #[cfg(not(duel))]
    assert_eq!(&priorities[..5], predictions.as_slice());
    let gear = CASES.map(|i| {
        let cart = market.cart(i);
        let [s] = candidates[i].items else { panic!() };
        json!({
            "id":i, "price":cart.price, "lots":cart.lots,
            "stats":[s.strength,s.armor,s.bonus_armor,
                     s.ratings[0],s.ratings[1],s.ratings[2],s.ratings[3]]
        })
    });
    println!(
        "{}",
        json!({
            "groups":GROUPS,"seed":SEED,"duration_us":120_000_000,
            "snapshot":CAPTURE,"realm":REALM,"budget":BUDGET,
            "unique":market.unique,"feasible":market.feasible,"priorities":priorities,
            "gear":gear,"predictions":predictions,"digest":prepared.receipt().digest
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
                "vs_93_pp":standing.gain_pct,"se_pp":standing.standard_error_pp,
                "pick":CASES[pick],"vs_pick_pp":r.percent,"pick_se_pp":r.standard_error_pp,
                "leader":CASES[gap.leader],"delta_dps":gap.delta_dps,"se_dps":gap.standard_error
            })
        })
        .collect::<Vec<_>>();
    println!(
        "{}",
        json!({"rows":rows,"unresolved":check.directly_close(if cfg!(duel) {3.3} else {3.2}).unwrap()})
    );
}
