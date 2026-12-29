//! A prospective comparison of exactly two preselected carts.
//! The seed schedule and both IDs are fixed before resolving the market.
use retail_formulas::fury::rotation::hybrid::{Comparison, SlayerTiming};
use retail_market::{
    catalog::{Catalog, Wearer},
    dbc, equipment, levels,
    prepared::Prepared,
    reservations::Plan,
};
use std::path::Path;
fn main() {
    let workers = std::env::args().nth(1).unwrap().parse::<usize>().unwrap();
    let realm = std::env::args().nth(2).unwrap().parse::<u32>().unwrap();
    let (seed0, ids, lots, prices, counts, base, source) = match realm {
        1151 => (
            79_168_133u64,
            [0, 10],
            [[0, 0], [1_859_362_742, 0]],
            [0, 7019900],
            (40, 19),
            "human",
            include_str!("../independent-market/inputs/Independent-81-human.simc"),
        ),
        3693 => (
            179_168_133u64,
            [29, 28],
            [[1858216519, 1860555162], [1858216519, 1858048532]],
            [10511000; 2],
            (52, 45),
            "dwarf",
            include_str!("../independent-market/inputs/Independent-81-dwarf.simc"),
        ),
        _ => panic!("unknown pair"),
    };
    let seeds: [u64; 16] = std::array::from_fn(|i| seed0 + 1_000_003 * (i as u64));
    let input = source
        .replacen(
            &format!("Independent-81-{base}"),
            "Independent-81-maghar_orc",
            1,
        )
        .replacen(&format!("race={base}\n"), "race=maghar_orc\n", 1);
    let req = equipment::Request::parse(&input, false).unwrap();
    let root = Path::new("../../apps/web/tests/auction/completion/fixtures");
    let db = dbc::load(Path::new("data")).unwrap();
    let scales = levels::load(Path::new("data")).unwrap();
    let key = "us-20261225-0018";
    let jobs = [(key, realm, 12_500_000)];
    let plan =
        Plan::for_equipment(&jobs, &[req.wearer()], &[true], true, workers, 192 << 20).unwrap();
    let actor = equipment::resolve_all(vec![req], root, &db, &scales, &plan)
        .unwrap()
        .pop()
        .unwrap();
    let catalog = Catalog::load(root, key).unwrap();
    let prepared = Prepared::load_many(
        &catalog,
        realm,
        12_500_000,
        &db,
        &scales,
        &[Wearer::MagharOrc81],
    )
    .unwrap();
    let market = prepared[0]
        .exhaustive_stat_only(&actor.actor, workers)
        .unwrap();
    assert_eq!((market.feasible, market.unique), counts);
    let all = market.candidates();
    let pair = [0, 1].map(|p| {
        let idx = ids[p];
        assert_eq!(market.cart(idx).lots, lots[p]);
        assert_eq!(market.cart(idx).price, prices[p]);
        let stats = all[idx].items[0];
        if realm == 1151 {
            assert_eq!(
                stats.ratings,
                [[143., 139., 71., 133.], [131., 139., 92., 124.]][p]
            );
        } else if p == 0 {
            assert_eq!(stats.ratings, [96., 93., 66., 93.]);
        }
        all[idx]
    });
    println!("seed,groups,reference,alternative,gain_pct,se_pp");
    for seed in seeds {
        let config = Comparison {
            branch: actor.actor.branch(),
            timing: SlayerTiming::M70,
            duration_us: 120_000_000,
            seed,
            groups: 2048,
            workers,
            batch_size: 1,
        };
        let r = config.compare(&pair).unwrap();
        let g = r[1].gain;
        println!(
            "{seed},2048,{},{},{},{}",
            r[0].dps, r[1].dps, g.percent, g.standard_error_pp
        );
    }
}
