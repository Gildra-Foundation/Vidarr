//! Two disjoint plate slots with no other effects or uniqueness constraints.
//! Use only validated offers from extract_fury_static.py, one realm at a time.
//! [--profile PATH] static|curve|pick|full|adaptive|confirm|paired|combined MARKET BUDGET_COPPER WORKERS [SEED GROUPS BATCH_SIZE]
#[path = "support/profile.rs"]
mod profile;

use retail_formulas::fury::{
    elkardia,
    equipped::ItemStats,
    profile::Control,
    rotation::hybrid::{Candidate, Comparison, Equipment, GearRow, SlayerTiming},
};
use retail_formulas::selection::pairs::{self, Cart, Offer};
use std::{
    collections::BTreeSet,
    io::{self, Write},
};

const HEADER: &str =
    "slot\tlot\titem\tprice_copper\tquantity\tstrength\tarmor\tcrit\thaste\tmastery\tversatility";

fn offers(text: &str) -> [Vec<Offer<6>>; 2] {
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
            let (src, base) = elkardia::SLOTS[[0, 3][slot]];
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

const ORIGINAL: &str = include_str!("../../fury-poc/hero.simc");
type Row = (Cart, [ItemStats; 1]);

fn variants(slots: &[Vec<Offer<6>>; 2], budget: u64) -> impl Iterator<Item = (u128, Row)> + '_ {
    let mut fixed = [0u32; 6];
    for (i, (_, row)) in elkardia::SLOTS.iter().enumerate() {
        if i != 0 && i != 3 {
            for (dst, src) in fixed.iter_mut().zip(row) {
                *dst += u32::from(*src);
            }
        }
    }
    pairs::disjoint(&slots[0], &slots[1], budget).map(move |group| {
        let [strength, armor, c, h, m, v] =
            std::array::from_fn(|i| group.stats[i] as f64 + f64::from(fixed[i]));
        (
            group.count,
            (
                group.cheapest,
                [ItemStats {
                    strength,
                    armor,
                    bonus_armor: 0.,
                    ratings: [c, h, m, v],
                }],
            ),
        )
    })
}

fn combinations(slots: &[Vec<Offer<6>>; 2], budget: u64) -> (u128, Vec<Row>) {
    let mut count = 0;
    let mut result = variants(slots, budget)
        .map(|(n, row)| {
            count += n;
            row
        })
        .collect::<Vec<_>>();
    result.sort_unstable_by_key(|r| r.0);
    assert_eq!(result[0].0.price, 0);
    (count, result)
}

struct Market {
    feasible: u128,
    unique: usize,
    carts: Vec<Row>,
    // Only the shortlist needs a mapping to the old global price order.
    indices: Option<Vec<usize>>,
}
impl Market {
    fn id(&self, local: usize) -> usize {
        self.indices.as_ref().map_or(local, |ids| ids[local])
    }
}

fn streamed(
    slots: &[Vec<Offer<6>>; 2],
    budget: u64,
    template: Candidate<'_>,
    workers: usize,
) -> io::Result<Market> {
    let mut feasible = 0;
    let mut unique = 0;
    let mut equipped = None;
    let purchases = variants(slots, budget).filter_map(|(n, row)| {
        feasible += n;
        unique += 1;
        if row.0.price == 0 {
            equipped = Some(row);
            None
        } else {
            Some(row)
        }
    });
    let best = retail_formulas::selection::stream::top_five(
        purchases,
        workers,
        |row| row.0,
        |(_, items)| {
            template.build.static_priority(
                template.race,
                items,
                template.full_plate,
                template.weapons,
            )
        },
    )
    .map_err(|e| io::Error::other(format!("{e:?}")))?;
    let mut carts = vec![equipped.ok_or_else(|| io::Error::other("missing equipped pair"))?];
    carts.extend(best.into_iter().map(|r| r.value));
    carts.sort_unstable_by_key(|r| r.0);

    // Reconstruct stable IDs with a second merge, without another formula
    // evaluation or a table of all intermediate carts.
    let mut ids = vec![0; carts.len()];
    for group in pairs::disjoint(&slots[0], &slots[1], budget) {
        for (i, (cart, _)) in carts.iter().enumerate().skip(1) {
            ids[i] += usize::from(group.cheapest < *cart);
        }
    }
    Ok(Market {
        feasible,
        unique,
        carts,
        indices: Some(ids),
    })
}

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
    let template = actor.candidate();
    let paired = matches!(mode.as_str(), "paired" | "combined");
    let rounds = paired || matches!(mode.as_str(), "adaptive" | "confirm");
    assert!(rounds || matches!(mode.as_str(), "static" | "curve" | "pick" | "full"));
    let data = std::fs::read_to_string(args.next().unwrap())?;
    let budget = args.next().unwrap().parse().unwrap();
    let workers: usize = args.next().unwrap().parse().unwrap();
    assert!(workers > 0);
    let slots = offers(&data);
    let market = if matches!(mode.as_str(), "full" | "curve") {
        let (feasible, carts) = combinations(&slots, budget);
        Market {
            feasible,
            unique: carts.len(),
            carts,
            indices: None,
        }
    } else {
        streamed(&slots, budget, template, workers)?
    };
    let feasible = market.feasible;
    let carts = &market.carts;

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
        market.unique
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
        // Bind the five owned payloads to the checked actor. Re-evaluating
        // their static scores here costs at most five formula calls.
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
            let c = carts[id].0;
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
                    let result = streamed(&slots, budget, template, workers).unwrap();
                    assert_eq!((result.unique, result.feasible), (subset.len(), count));
                    assert_eq!(result.indices.as_ref().unwrap(), &expected);
                    assert_eq!(result.carts.len(), expected.len());
                    for (i, &id) in expected.iter().enumerate() {
                        assert_eq!(result.id(i), id);
                        assert_eq!(result.carts[i].0, all[id].0);
                        assert_eq!(result.carts[i].1[0].ratings, all[id].1[0].ratings);
                    }
                }
            }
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
