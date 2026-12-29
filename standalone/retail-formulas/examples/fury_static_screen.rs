//! Two disjoint plate slots with no other effects or uniqueness constraints.
//! Use only validated offers from extract_fury_static.py, one realm at a time.
//! static|curve|pick|full|adaptive|confirm|paired MARKET BUDGET_COPPER WORKERS [SEED GROUPS BATCH_SIZE]
#[path = "support/thane.rs"]
mod thane;

use retail_formulas::fury::{
    equipped::ItemStats,
    priority::Branch,
    rotation::hybrid::{Candidate, Comparison, Equipment, GearRow, SlayerTiming},
};
use std::{
    collections::{BTreeMap, BTreeSet},
    io::{self, Write},
};

const HEADER: &str =
    "slot\tlot\titem\tprice_copper\tquantity\tstrength\tarmor\tcrit\thaste\tmastery\tversatility";
type Stats = [u32; 6];

#[derive(Clone, Copy)]
struct Offer {
    lot: u64,
    price: u64,
    stats: Stats,
}

#[derive(Clone, Copy, PartialOrd, Ord, PartialEq, Eq, Debug)]
struct Cart {
    price: u64,
    head: u64,
    chest: u64,
}

fn offers(text: &str) -> [Vec<Offer>; 2] {
    let mut lines = text.lines();
    assert_eq!(lines.next(), Some(HEADER));
    let mut seen = BTreeSet::new();
    let mut equipped = [false; 2];
    let mut slots = [Vec::new(), Vec::new()];
    for line in lines {
        let mut fields = line.split('\t');
        let slot = match fields.next().unwrap() {
            "head" => 0,
            "chest" => 1,
            _ => panic!("unsupported slot"),
        };
        let mut next = || fields.next().unwrap().parse::<u64>().unwrap();
        let [lot, item, price, quantity] = std::array::from_fn(|_| next());
        let stats = std::array::from_fn(|_| u32::try_from(next()).unwrap());
        assert!(item > 0 && quantity == 1 && fields.next().is_none());
        if lot == 0 {
            let (src, base) = thane::elkardia::SLOTS[[0, 3][slot]];
            assert!(src.contains(&format!(",id={item},")));
            assert!(!equipped[slot] && price == 0 && stats == base.map(u32::from));
            equipped[slot] = true;
        } else {
            assert!(price > 0 && seen.insert(lot));
        }
        slots[slot].push(Offer { lot, price, stats });
    }
    assert!(equipped.into_iter().all(|v| v));
    slots
}

fn combinations(slots: &[Vec<Offer>; 2], budget: u64) -> (usize, Vec<(Cart, [ItemStats; 1])>) {
    let mut count = 0;
    let mut cheapest = BTreeMap::<Stats, Cart>::new();
    for h in &slots[0] {
        if h.price > budget {
            continue;
        }
        for c in &slots[1] {
            if c.price > budget - h.price {
                continue;
            }
            let key = std::array::from_fn(|i| h.stats[i].checked_add(c.stats[i]).unwrap());
            let cart = Cart {
                price: h.price + c.price,
                head: h.lot,
                chest: c.lot,
            };
            count += 1;
            // Both slots have already been assigned. No future choices can
            // compete for stock. Equal totals share all damage terms here.
            cheapest
                .entry(key)
                .and_modify(|v| *v = cart.min(*v))
                .or_insert(cart);
        }
    }
    let mut fixed = [0u32; 6];
    for (i, (_, row)) in thane::elkardia::SLOTS.iter().enumerate() {
        if i != 0 && i != 3 {
            for (dst, src) in fixed.iter_mut().zip(row) {
                *dst += u32::from(*src);
            }
        }
    }
    let mut result = cheapest
        .into_iter()
        .map(|(stats, cart)| {
            let [strength, armor, c, h, m, v] =
                std::array::from_fn(|i| f64::from(stats[i]) + f64::from(fixed[i]));
            (
                cart,
                [ItemStats {
                    strength,
                    armor,
                    bonus_armor: 0.,
                    ratings: [c, h, m, v],
                }],
            )
        })
        .collect::<Vec<_>>();
    result.sort_unstable_by_key(|r| r.0);
    assert_eq!(result[0].0.price, 0);
    (count, result)
}

fn main() -> io::Result<()> {
    let mut args = std::env::args().skip(1);
    let mode = args.next().unwrap();
    let paired = mode == "paired";
    let rounds = paired || matches!(mode.as_str(), "adaptive" | "confirm");
    assert!(rounds || matches!(mode.as_str(), "static" | "curve" | "pick" | "full"));
    let data = std::fs::read_to_string(args.next().unwrap())?;
    let budget = args.next().unwrap().parse().unwrap();
    let workers: usize = args.next().unwrap().parse().unwrap();
    assert!(workers > 0);
    let slots = offers(&data);
    let (feasible, carts) = combinations(&slots, budget);
    let build = thane::control(&thane::selected(), 0);
    let template = thane::candidate(&build);
    let inputs = || {
        carts
            .iter()
            .map(|(_, items)| Candidate { items, ..template })
            .collect::<Vec<_>>()
    };
    let mut out = io::BufWriter::new(io::stdout().lock());
    writeln!(
        out,
        "market\t{budget}\t{}\t{}\t{feasible}\t{}",
        slots[0].len(),
        slots[1].len(),
        carts.len()
    )?;
    let extra = if paired {
        "\tseed\tgroups\tpick_index\tvs_pick_pct\tvs_pick_se_pp"
    } else if rounds {
        "\tseed\tgroups"
    } else {
        ""
    };
    writeln!(out,"stage\trank\tindex\thead_lot\tchest_lot\tprice_copper\tpriority\tdps\tse\tgain_pct\tgain_se_pp\tcontender{extra}")?;
    let mut prediction = |rank: usize, id: usize, priority: f64| -> io::Result<()> {
        let c = carts[id].0;
        let empty = if paired {
            "\t-\t-\t-\t-\t-"
        } else if rounds {
            "\t-\t-"
        } else {
            ""
        };
        writeln!(
            out,
            "static\t{rank}\t{id}\t{}\t{}\t{}\t{priority}\t-\t-\t-\t-\t-{empty}",
            c.head, c.chest, c.price
        )
    };
    if mode == "curve" {
        assert!(args.next().is_none());
        let scores = Candidate::static_priorities(&inputs(), workers).unwrap();
        let mut ids: Vec<_> = (0..scores.len()).collect();
        ids.sort_unstable_by(|&a, &b| scores[b].total_cmp(&scores[a]).then(a.cmp(&b)));
        for (i, id) in ids.into_iter().enumerate() {
            prediction(i + 1, id, scores[id])?;
        }
        return out.flush();
    }
    let screen = if mode == "full" {
        None
    } else {
        let screen = template
            .screen_gear(&carts[1..], workers, |(_, items)| {
                Ok(Equipment {
                    items,
                    full_plate: template.full_plate,
                    weapons: template.weapons,
                })
            })
            .unwrap();
        for (i, (id, score)) in screen.predictions().enumerate() {
            prediction(i + 1, id, score)?;
        }
        // Persist all predicted purchases before building the first rotation.
        out.flush()?;
        if mode == "static" {
            assert!(args.next().is_none());
            return Ok(());
        }
        Some(screen)
    };
    let config = Comparison {
        branch: Branch::Thane,
        timing: SlayerTiming::M70,
        duration_us: 120_000_000,
        seed: args.next().unwrap().parse().unwrap(),
        groups: args.next().unwrap().parse().unwrap(),
        workers,
        batch_size: args.next().unwrap().parse().unwrap(),
    };
    assert!(args.next().is_none());
    let mut publish = |stage: &str, rows: &[GearRow], seed: u64, groups: usize| -> io::Result<()> {
        let suffix = if rounds {
            format!("\t{seed}\t{groups}")
        } else {
            String::new()
        };
        for (i, row) in rows.iter().enumerate() {
            let r = row.standing;
            let id = r.index;
            let c = carts[id].0;
            let pair = if paired {
                if let Some((id, g)) = row.against_pick {
                    format!("\t{id}\t{}\t{}", g.percent, g.standard_error_pp)
                } else {
                    "\t-\t-\t-".to_owned()
                }
            } else {
                String::new()
            };
            writeln!(
                out,
                "{stage}\t{}\t{id}\t{}\t{}\t{}\t\t{}\t{}\t{}\t{}\t{}{suffix}{pair}",
                i + 1,
                c.head,
                c.chest,
                c.price,
                row.score.dps,
                row.score.standard_error,
                r.gain_pct,
                r.standard_error_pp,
                u8::from(r.contender)
            )?;
        }
        out.flush()
    };
    if let Some(screen) = screen {
        let check = if paired {
            screen.verify_paired(config, 2.)
        } else {
            screen.verify(config, 2.)
        }
        .unwrap();
        publish("pick", check.ranking(), check.seed(), check.groups())?;
        if mode == "confirm" || ((mode == "adaptive" || paired) && check.needs_refinement()) {
            let larger = config.groups.checked_mul(4).unwrap();
            let refined = check.confirm(larger).unwrap();
            publish(
                "refined",
                refined.ranking(),
                refined.seed(),
                refined.groups(),
            )?;
        }
        Ok(())
    } else {
        publish(
            "full",
            &config.rank(&inputs(), 2.).unwrap(),
            config.seed,
            config.groups,
        )
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    const MARKET: &str =
        include_str!("../../../docs/gildra-engine/fury-rotation/hybrid/static-screen/market.tsv");

    #[test]
    fn only_cheapest_equivalent_cart_survives_after_budget_and_stock_checks() {
        let mut slots = offers(MARKET);
        let (n, carts) = combinations(&slots, 10_000_000);
        assert_eq!((n, carts.len()), (10537, 3579));
        let (_, only) = combinations(&slots, 0);
        let [equipped] = thane::elkardia::GEAR;
        assert_eq!(only.len(), 1);
        let s = only[0].1[0];
        assert_eq!(
            (s.strength, s.armor, s.ratings),
            (equipped.strength, equipped.armor, equipped.ratings)
        );
        for v in &mut slots {
            v.reverse();
        }
        let (_, reversed) = combinations(&slots, 10_000_000);
        assert!(carts.iter().map(|r| r.0).eq(reversed.iter().map(|r| r.0)));
        assert!(carts.iter().all(|r| r.0.price <= 10_000_000));
    }

    #[test]
    fn lower_budgets_reproduce_the_same_prefix_and_parallel_scores() {
        let build = thane::control(&thane::selected(), 0);
        let template = thane::candidate(&build);
        let slots = offers(MARKET);
        let (_, all) = combinations(&slots, 10_000_000);
        let scores = |carts: &[(Cart, [ItemStats; 1])], workers| {
            let inputs: Vec<_> = carts
                .iter()
                .map(|(_, items)| Candidate { items, ..template })
                .collect();
            Candidate::static_priorities(&inputs, workers).unwrap()
        };
        let serial = scores(&all, 1);
        assert!(Candidate::static_priorities(&[], 0).is_err());
        assert!(scores(&[], 4).is_empty());
        for limit in [
            0, 742_499, 742_500, 5_000_000, 9_989_999, 9_990_000, 10_000_000,
        ] {
            let (_, subset) = combinations(&slots, limit);
            let n = all.partition_point(|r| r.0.price <= limit);
            assert!(subset.iter().map(|r| r.0).eq(all[..n].iter().map(|r| r.0)));
            assert_eq!(scores(&subset, 4), serial[..n]);
        }
    }

    #[test]
    fn duplicate_lots_or_corrupted_equipped_rows_cannot_enter_the_search() {
        for data in [
            format!("{MARKET}{}\n", MARKET.lines().nth(2).unwrap()),
            MARKET.replacen("\t154029\t", "\t1234\t", 1),
        ] {
            assert!(std::panic::catch_unwind(|| offers(&data)).is_err());
        }
    }
}
