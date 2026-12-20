//! Resolve a pinned auction snapshot once. Preserve variant discovery order,
//! exact physical lot IDs, rejection reasons and lexicographic price ties.
use super::exchange::{encode, parse, Check};
use serde::Deserialize;
use serde_json::{value::RawValue, Value};
use std::collections::{HashMap, HashSet};

type Id = u64;
type Lot = (Id, u64, u64);
type Receipt = (u128, Vec<Id>);

#[derive(Deserialize)]
struct Catalog {
    items: HashMap<Id, (Vec<String>, Vec<Id>)>,
    suffixes: HashSet<Id>,
}

#[derive(Deserialize)]
struct Document<'a> {
    #[serde(borrow)]
    auctions: Vec<&'a RawValue>,
}

#[derive(Deserialize)]
struct Row {
    id: Id,
    item: Value,
    #[serde(default = "zero")]
    buyout: Value,
    #[serde(default)]
    quantity: Value,
}

fn zero() -> Value {
    Value::from(0)
}

impl Catalog {
    fn resolve(&self, id: Id, item: &Value) -> Check<Id> {
        let (scales, choices) = self.items.get(&id).ok_or("outsideCatalog")?;
        if scales.len() != 1 || scales[0] != "0" {
            return Err("unresolvedScaling");
        }
        if item
            .as_object()
            .unwrap()
            .keys()
            .any(|k| k != "id" && k != "bonus_lists")
        {
            return Err("unresolvedPayload");
        }
        let bonuses = match item.get("bonus_lists") {
            None => &[][..],
            Some(Value::Array(values)) => values.as_slice(),
            _ => return Err("unresolvedSuffix"),
        };
        match bonuses {
            [] if choices.is_empty() => Ok(0),
            [suffix] => suffix
                .as_u64()
                .filter(|v| *v > 0 && self.suffixes.contains(v) && choices.contains(v))
                .ok_or("unresolvedSuffix"),
            _ => Err("unresolvedSuffix"),
        }
    }
}

fn cheapest(lots: &[Lot]) -> (Receipt, Option<Receipt>) {
    // At most two copies of one equipment variant can be worn. A valid
    // pair buys one entire stack or two independent lots, even with ties.
    let mut single = None;
    let mut pair = None;
    for &(id, price, quantity) in lots {
        if quantity >= 2 {
            let stack = (price as u128, vec![id]);
            if pair.as_ref().is_none_or(|best| stack < *best) {
                pair = Some(stack);
            }
        }
        if let Some((prior, other)) = single {
            let both = (
                price as u128 + prior as u128,
                vec![id.min(other), id.max(other)],
            );
            if pair.as_ref().is_none_or(|best| both < *best) {
                pair = Some(both);
            }
        }
        single = Some(single.map_or((price, id), |best| (price, id).min(best)));
    }
    let (price, id) = single.expect("only nonempty lot groups");
    ((price as u128, vec![id]), pair)
}

pub fn index(config: &[u8], data: &[u8]) -> Check<Vec<u8>> {
    let catalog: Catalog = parse(config)?;
    let document: Document =
        serde_json::from_slice(data).map_err(|_| "Invalid auction snapshot")?;
    let mut seen = HashMap::<Id, &RawValue>::with_capacity(document.auctions.len());
    let mut counts = HashMap::<&str, u64>::new();
    let mut positions = HashMap::new();
    let mut groups = Vec::<(Id, Id, Vec<Lot>)>::new();
    for raw in document.auctions {
        let row: Row = parse(raw.get().as_bytes())?;
        if row.id == 0 {
            return Err("Invalid auction ID");
        }
        if let Some(previous) = seen.insert(row.id, raw) {
            if previous.get() != raw.get()
                && parse::<Value>(previous.get().as_bytes())?
                    != parse::<Value>(raw.get().as_bytes())?
            {
                return Err("Conflicting auction ID");
            }
            continue;
        }
        let id = row.item["id"]
            .as_u64()
            .filter(|id| *id > 0)
            .ok_or("Invalid item ID")?;
        let suffix = match catalog.resolve(id, &row.item) {
            Ok(id) => id,
            Err(reason) => {
                *counts.entry(reason).or_default() += 1;
                continue;
            }
        };
        let price = row.buyout.as_u64().ok_or("Invalid buyout")?;
        let quantity = row
            .quantity
            .as_u64()
            .filter(|v| *v > 0)
            .ok_or("Invalid quantity")?;
        if price == 0 {
            *counts.entry("bidOnly").or_default() += 1;
            continue;
        }
        let index = *positions.entry((id, suffix)).or_insert_with(|| {
            groups.push((id, suffix, Vec::new()));
            groups.len() - 1
        });
        groups[index].2.push((row.id, price, quantity));
        *counts
            .entry(if suffix == 0 {
                "baseBuyout"
            } else {
                "suffixBuyout"
            })
            .or_default() += 1;
    }
    let rows = groups
        .into_iter()
        .map(|(id, suffix, lots)| {
            let (one, two) = cheapest(&lots);
            (id, suffix, lots, one, two)
        })
        .collect::<Vec<_>>();
    encode(&(counts, rows))
}

#[test]
fn same_price_is_decided_by_sorted_ids() {
    assert_eq!(
        cheapest(&[(9, 3, 2), (4, 2, 1), (3, 1, 1)]),
        ((1, vec![3]), Some((3, vec![3, 4])))
    );
    assert_eq!(
        cheapest(&[(3, 1, 1), (4, 2, 1), (2, 3, 5)]).1,
        Some((3, vec![2]))
    );
    assert_eq!(cheapest(&[(8, 2, 1)]).1, None);
}
