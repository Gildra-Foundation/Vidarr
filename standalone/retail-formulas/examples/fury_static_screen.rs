//! Two disjoint plate slots with no other effects or uniqueness constraints.
//! Use only validated offers from extract_fury_static.py, one realm at a time.
//! [--profile PATH] static|curve|pick|full|adaptive|confirm|paired|combined MARKET BUDGET_COPPER WORKERS [SEED GROUPS BATCH_SIZE]
#[path = "support/profile.rs"]
mod profile;

use retail_formulas::fury::{
    elkardia, plate,
    profile::Control,
    rotation::hybrid::{Candidate, Comparison, GearRow, SlayerTiming},
};
use retail_formulas::selection::pairs::Offer;
use std::io::{self, Write};

const HEADER: &str =
    "slot\tlot\titem\tprice_copper\tquantity\tstrength\tarmor\tcrit\thaste\tmastery\tversatility";

fn offers(text: &str) -> plate::Slots {
    let mut lines = text.lines();
    assert_eq!(lines.next(), Some(HEADER));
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
            let (src, base) = elkardia::SLOTS[[0, 3][slot]];
            assert!(src.contains(&format!(",id={item},")));
            assert!(!equipped[slot] && price == 0 && stats == base.map(u32::from));
            equipped[slot] = true;
        } else {
            slots[slot].push(Offer { lot, price, stats });
        }
    }
    assert!(equipped.into_iter().all(|v| v));
    slots
}

const ORIGINAL: &str = include_str!("../../fury-poc/hero.simc");

fn main() -> io::Result<()> {
    let mut args = std::env::args().skip(1);
    let mut mode = args.next().unwrap();
    let source = if mode == "--profile" {
        let path = args
            .next()
            .ok_or_else(|| io::Error::other("missing --profile path"))?;
        mode = args
            .next()
            .ok_or_else(|| io::Error::other("missing mode"))?;
        std::fs::read_to_string(path)?
    } else {
        ORIGINAL.to_owned()
    };
    // These two TSV fixtures are only valid for the level-81 control.
    let actor = profile::checked(Control::Elkardia, &source)?;
    if !actor.excluded_omnium().is_empty() {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            format!(
                "Unmodeled Omnium runes before scoring {:?}",
                actor.excluded_omnium()
            ),
        ));
    }
    let paired = matches!(mode.as_str(), "paired" | "combined");
    let rounds = paired || matches!(mode.as_str(), "adaptive" | "confirm");
    assert!(rounds || matches!(mode.as_str(), "static" | "curve" | "pick" | "full"));
    let data = std::fs::read_to_string(args.next().unwrap())?;
    let budget = args.next().unwrap().parse().unwrap();
    let workers: usize = args.next().unwrap().parse().unwrap();
    assert!(workers > 0);
    let slots = offers(&data);
    let [heads, chests] = slots.each_ref().map(|rows| rows.len() + 1);
    let market = if matches!(mode.as_str(), "full" | "curve") {
        plate::exhaustive(&actor, slots, budget, workers)
    } else {
        plate::streamed(&actor, slots, budget, workers)
    }
    .map_err(|e| io::Error::other(format!("{e:?}")))?;
    let mut out = io::BufWriter::new(io::stdout().lock());
    writeln!(
        out,
        "market\t{budget}\t{heads}\t{chests}\t{}\t{}",
        market.feasible, market.unique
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
        let c = market.cart(id);
        let id = market.id(id);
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
            c.lots[0], c.lots[1], c.price
        )
    };
    if mode == "curve" {
        assert!(args.next().is_none());
        let scores = Candidate::static_priorities(&market.candidates(), workers).unwrap();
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
        let screen = market
            .screen()
            .map_err(|e| io::Error::other(format!("{e:?}")))?;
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
        branch: actor.branch(),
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
            let c = market.cart(id);
            let id = market.id(id);
            let pair = if paired {
                if let Some((id, g)) = row.against_pick {
                    let id = market.id(id);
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
                c.lots[0],
                c.lots[1],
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
        let repeat = match mode.as_str() {
            "confirm" => true,
            "combined" => check.unresolved(),
            "adaptive" | "paired" => check.needs_refinement(),
            _ => false,
        };
        if repeat {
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
            &config.rank(&market.candidates(), 2.).unwrap(),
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

    use retail_formulas::{fury::equipped::ItemStats, selection::pairs::Cart};

    fn combinations(slots: &plate::Slots, budget: u64) -> (u128, Vec<(Cart, [ItemStats; 1])>) {
        let actor = Control::Elkardia.load_static(ORIGINAL).unwrap();
        let market = plate::exhaustive(&actor, slots.clone(), budget, 1).unwrap();
        let rows = market
            .candidates()
            .into_iter()
            .enumerate()
            .map(|(i, candidate)| (market.cart(i), [candidate.items[0]]))
            .collect();
        (market.feasible, rows)
    }

    #[test]
    fn only_cheapest_equivalent_cart_survives_after_budget_and_stock_checks() {
        let mut slots = offers(MARKET);
        let (n, carts) = combinations(&slots, 10_000_000);
        assert_eq!((n, carts.len()), (10537, 3579));
        let (_, only) = combinations(&slots, 0);
        let [equipped] = elkardia::GEAR;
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
        let actor = Control::Elkardia.load_static(ORIGINAL).unwrap();
        let template = actor.candidate();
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
    fn bounded_windows_preserve_global_price_order_and_never_promote_the_baseline() {
        let us = include_str!(
            "../../../docs/gildra-engine/fury-rotation/hybrid/static-screen/us-3676/market.tsv"
        );
        let choices = include_str!(
            "../../../docs/gildra-engine/fury-rotation/hybrid/profile/choices/build3.simc"
        );
        for (text, source) in [(MARKET, ORIGINAL), (us, choices)] {
            let actor = Control::Elkardia.load_static(source).unwrap();
            let template = actor.candidate();
            let mut slots = offers(text);
            let (_, all) = combinations(&slots, 10_000_000);
            let inputs = all
                .iter()
                .map(|(_, items)| Candidate { items, ..template })
                .collect::<Vec<_>>();
            let scores = Candidate::static_priorities(&inputs, 1).unwrap();
            for v in &mut slots {
                v.reverse();
            }
            for budget in [0, 50_000, 742_500, 6_981_400, 9_989_999, 10_000_000] {
                let (count, subset) = combinations(&slots, budget);
                let mut expected = (1..subset.len()).collect::<Vec<_>>();
                expected.sort_by(|&a, &b| scores[b].total_cmp(&scores[a]));
                expected.truncate(5);
                expected.push(0);
                expected.sort_unstable();
                for workers in [1, 8] {
                    let result = plate::streamed(&actor, slots.clone(), budget, workers).unwrap();
                    assert_eq!((result.unique, result.feasible), (subset.len(), count));
                    let inputs = result.candidates();
                    assert_eq!(inputs.len(), expected.len());
                    for (i, &id) in expected.iter().enumerate() {
                        assert_eq!(result.id(i), id);
                        assert_eq!(result.cart(i), all[id].0);
                        assert_eq!(inputs[i].items[0].ratings, all[id].1[0].ratings);
                    }
                }
            }
        }
    }

    #[test]
    fn duplicate_lots_or_corrupted_equipped_rows_cannot_enter_the_search() {
        let actor = Control::Elkardia.load_static(ORIGINAL).unwrap();
        let data = format!("{MARKET}{}\n", MARKET.lines().nth(2).unwrap());
        assert!(matches!(
            plate::streamed(&actor, offers(&data), 0, 1),
            Err(plate::Error::InvalidLot(_))
        ));
        let data = MARKET.replacen("\t154029\t", "\t1234\t", 1);
        assert!(std::panic::catch_unwind(|| offers(&data)).is_err());
    }
}
