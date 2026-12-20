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
    enhancements: Option<Enhancements>,
}

#[derive(Deserialize)]
struct Document<'a> {
    #[serde(borrow)]
    auctions: Vec<&'a RawValue>,
}

#[derive(Deserialize)]
struct Listings<'a> {
    auctions: Vec<Row>,
    #[serde(borrow)]
    commodities: Option<&'a RawValue>,
}

#[derive(Deserialize)]
struct Enhancements {
    products: HashMap<Id, (Id, Id, String)>,
    enchants: HashMap<Id, Vec<Value>>,
}

#[derive(Deserialize)]
struct Commodity {
    item: Value,
    #[serde(default)]
    id: Value,
    #[serde(default)]
    quantity: Value,
    #[serde(default)]
    unit_price: Value,
}

type Product = (Id, Value, Vec<(u64, Id, u64)>);

impl Enhancements {
    /// Parse only the commodity section of the same pinned snapshot. Prices
    /// here are per unit, unlike the all-or-nothing equipment stacks.
    fn offers(&self, raw: Option<&RawValue>) -> Check<Vec<Product>> {
        let rows: Vec<Commodity> = parse(raw.ok_or("Missing commodity market")?.get().as_bytes())?;
        let mut products = vec![];
        let mut seen = HashSet::new();
        let mut indices = HashMap::new();
        for row in rows {
            let Some(item) = row.item.as_object().filter(|o| o.len() == 1) else {
                continue;
            };
            let Some(product) = item.get("id").and_then(Value::as_u64) else {
                continue;
            };
            let Some((effect, kind, _)) = self.products.get(&product) else {
                continue;
            };
            let positive = |x: Value| {
                x.as_u64()
                    .filter(|n| *n > 0)
                    .ok_or("Invalid enhancement price or quantity")
            };
            let id = positive(row.id)?;
            let price = positive(row.unit_price)?;
            let quantity = positive(row.quantity)?;
            if !seen.insert(id) {
                return Err("Invalid enhancement price or quantity");
            }
            let Some(record) = self
                .enchants
                .get(effect)
                .and_then(|list| list.iter().find(|e| e["type"].as_u64() == Some(*kind)))
            else {
                continue;
            };
            let i = *indices.entry(product).or_insert_with(|| {
                products.push((product, record.clone(), vec![]));
                products.len() - 1
            });
            products[i].2.push((price, id, quantity));
        }
        for (_, _, offers) in &mut products {
            offers.sort_unstable()
        }
        Ok(products)
    }
}

#[derive(Deserialize)]
struct Payload {
    id: Id,
    #[serde(default = "empty")]
    bonus_lists: Value,
    #[serde(flatten)]
    extra: HashMap<String, serde::de::IgnoredAny>,
}

fn empty() -> Value {
    Value::Array(Vec::new())
}

#[derive(Deserialize)]
struct Row {
    id: Id,
    item: Payload,
    #[serde(default = "zero")]
    buyout: Value,
    #[serde(default)]
    quantity: Value,
}

fn zero() -> Value {
    Value::from(0)
}

impl Catalog {
    fn resolve(&self, id: Id, item: &Payload) -> Check<Id> {
        let (scales, choices) = self.items.get(&id).ok_or("outsideCatalog")?;
        if scales.len() != 1 || scales[0] != "0" {
            return Err("unresolvedScaling");
        }
        if !item.extra.is_empty() {
            return Err("unresolvedPayload");
        }
        let bonuses = item
            .bonus_lists
            .as_array()
            .ok_or("unresolvedSuffix")?
            .as_slice();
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

pub(crate) fn cheapest(lots: &[Lot]) -> (Receipt, Option<Receipt>) {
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
    let document: Listings = serde_json::from_slice(data).map_err(|_| "Invalid snapshot")?;
    let mut seen = HashMap::<Id, usize>::with_capacity(document.auctions.len());
    let mut repeated: Option<Document> = None;
    let mut counts = HashMap::<&str, u64>::new();
    let mut positions = HashMap::new();
    let mut groups = Vec::<(Id, Id, Vec<Lot>)>::new();
    for (pos, row) in document.auctions.into_iter().enumerate() {
        if row.id == 0 {
            return Err("Invalid auction ID");
        }
        if let Some(previous) = seen.insert(row.id, pos) {
            // Official snapshots normally have no collisions. Decode the full
            // original objects only if an ID actually occurs more than once.
            if repeated.is_none() {
                repeated = Some(serde_json::from_slice(data).map_err(|_| "Invalid snapshot")?);
            }
            let rows = &repeated.as_ref().unwrap().auctions;
            let (left, right) = (rows[previous].get(), rows[pos].get());
            if left != right
                && parse::<Value>(left.as_bytes())? != parse::<Value>(right.as_bytes())?
            {
                return Err("Conflicting auction ID");
            }
            continue;
        }
        let id = row.item.id;
        if id == 0 {
            return Err("Invalid item ID");
        }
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
    // Native receipt index. Preserve 64-bit IDs, the extra carry bit of
    // two prices, and source order. Variable-sized lot blocks stay packed
    // until the host needs an actual shopping list.
    let header = if let Some(enhancements) = catalog.enhancements {
        let products = enhancements.offers(document.commodities)?;
        counts.insert("permanentProducts", products.len() as u64);
        encode(&(counts, products))?
    } else {
        encode(&counts)?
    };
    let mut bytes = b"LOT1".to_vec();
    bytes.extend_from_slice(&(header.len() as u32).to_le_bytes());
    bytes.extend(header);
    for (base, suffix, lots) in groups {
        let ((cost, one), two) = cheapest(&lots);
        let (price, ids) = two.unwrap_or_default();
        for field in [
            base,
            suffix,
            cost as u64,
            one[0],
            price as u64,
            (price >> 64) as u64,
            ids.first().copied().unwrap_or(0),
            ids.get(1).copied().unwrap_or(0),
            lots.len() as u64,
        ] {
            bytes.extend_from_slice(&field.to_le_bytes());
        }
        for (id, price, qty) in lots {
            for field in [id, price, qty] {
                bytes.extend_from_slice(&field.to_le_bytes());
            }
        }
    }
    Ok(bytes)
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

/// Walk the already resolved, immutable lots without decoding a second snapshot.
pub(crate) fn prices(data: &[u8]) -> Check<HashMap<(Id, Id), [Option<Receipt>; 2]>> {
    let mut result = HashMap::new();
    if data.is_empty() {
        return Ok(result);
    }
    if data.get(..4) != Some(b"LOT1") {
        return Err("Invalid price index");
    }
    let size =
        u32::from_le_bytes(data.get(4..8).ok_or("Missing counts")?.try_into().unwrap()) as usize;
    let mut rest = data.get(8 + size..).ok_or("Truncated price index")?;
    while !rest.is_empty() {
        let (header, lots) = rest.split_at_checked(72).ok_or("Missing quote")?;
        let mut words = header
            .chunks_exact(8)
            .map(|w| u64::from_le_bytes(w.try_into().unwrap()));
        let [base, suffix, price, single, lo, hi, a, b, n] =
            std::array::from_fn(|_| words.next().unwrap());
        rest = lots
            .get((n as usize).checked_mul(24).ok_or("Invalid lot count")?..)
            .ok_or("Truncated lots")?;
        let two = (a != 0).then(|| {
            (
                ((hi as u128) << 64) | lo as u128,
                if b == 0 { vec![a] } else { vec![a, b] },
            )
        });
        result.insert((base, suffix), [Some((price as u128, vec![single])), two]);
    }
    Ok(result)
}
