//! Read-only dispute attribution. No scores, simulations or admitted purchases.
#![allow(dead_code)]
#[path = "../../../../../standalone/retail-market/src/catalog.rs"]
mod catalog;
#[path = "../../../../../standalone/retail-market/src/dbc.rs"]
mod dbc;
#[path = "../../../../../standalone/retail-market/src/intake.rs"]
mod intake;
#[path = "../../../../../standalone/retail-market/src/levels.rs"]
mod levels;
#[path = "../../../../../standalone/retail-market/src/snapshot.rs"]
mod snapshot;

use catalog::{Decision, Wearer};
use retail_formulas::{hybrid::NativeConversion, market_gear::Equipment};
use snapshot::{Auction, Item, Modifier};
use std::{
    collections::{BTreeMap, HashMap},
    fs::File,
    path::Path,
};

struct Conflict {
    table: &'static str,
    position: usize,
    native: u16,
    extra: Option<i32>,
    predicted: u16,
}

// Count which vetoed entries also fail another condition. Never construct an offer.
fn classify(
    a: &Auction,
    rule: Decision,
    w: Wearer,
    db: &dbc::Tables,
    table: &levels::Levels,
) -> &'static str {
    let Ok(r) = rule else { return "ineligible" };
    let conversion = NativeConversion::for_spec(72).unwrap();
    match intake::resolve(db, table, &a.item, r, conversion, w.level()) {
        Err("level_disagreement") => (),
        Err(_) => return "before_level_check",
        Ok(_) => panic!("conflict reached the intake"),
    }
    let (b, s, g) = db.resolve_for(&a.item, w.level()).unwrap();
    let Some(values) = s.applied(conversion) else {
        return "conversion";
    };
    if r.limited || r.set || s.socket != 0 || g != Equipment::default() {
        return "effect_or_limit";
    }
    if values
        .iter()
        .enumerate()
        .any(|(i, &v)| v != 0 && ![0, 2, 36, 27, 28, 29, 30].contains(&i))
    {
        return "other_stats";
    }
    if (r.kind[0] == 2) != b.weapon.is_some() || a.quantity != 1 {
        return "weapon_or_stack";
    }
    match (r.kind, r.slots) {
        ([4, 4, 1], 1) => "head",
        ([4, 4, 5 | 20], 8) => "chest",
        _ => "other_slot",
    }
}

fn main() {
    let data = Path::new("data");
    let fixtures = Path::new("../../apps/web/tests/auction/completion/fixtures");
    let db = dbc::load(data).unwrap();
    let regular = levels::load(data).unwrap();
    let supplement = regular.owned().unwrap();
    let mut conflicts = HashMap::new();
    for (name, file, table) in [
        ("base", "levels.json.gz", &regular),
        ("extra", "owned-levels.json.gz", &supplement),
    ] {
        let v = flate2::read::MultiGzDecoder::new(File::open(data.join(file)).unwrap());
        type Row = (i32, i32, Vec<i32>, Vec<[i32; 2]>, Option<i32>);
        let (_, rows): (String, Vec<Row>) = serde_json::from_reader(v).unwrap();
        let mut totals = [0; 3];
        for (i, (id, context, bonus_lists, mods, expected)) in rows.into_iter().enumerate() {
            let item = Item {
                id,
                context,
                bonus_lists,
                modifiers: mods
                    .into_iter()
                    .map(|[kind, value]| Modifier { kind, value })
                    .collect(),
                ..Default::default()
            };
            let Ok((mut input, stats)) = dbc::inputs_for(&item, 81) else {
                continue;
            };
            input.crafted_or_redirected = stats.crafted != [0, 0] || stats.redirect != 0;
            let a = db.levels.scale(input);
            input.player_level = 90;
            assert_eq!(a, db.levels.scale(input));
            let Ok(scaling) = a else { continue };
            if expected == Some(i32::from(scaling.level)) {
                continue;
            }
            let Ok((budget, _, _)) = db.resolve_for(&item, 81) else {
                totals[0] += 1;
                continue;
            };
            assert_eq!(budget.scaling.level, scaling.level);
            assert_eq!(
                table.check(&item, i32::from(scaling.level)),
                Err("level_disagreement")
            );
            let mut other = scaling.level;
            if input.drop_level > 0 && input.tuning > 0 {
                input.tuning = 0;
                other = db.levels.scale(input).map_or(0, |v| v.level);
            }
            totals[1 + usize::from(expected.is_none())] += 1;
            let previous = conflicts.insert(
                item,
                Conflict {
                    table: name,
                    position: i,
                    native: scaling.level,
                    extra: expected,
                    predicted: other,
                },
            );
            assert!(previous.is_none());
        }
        eprintln!("{name} allocation_veto, mismatch, conflicting_addons = {totals:?}");
    }
    let captures: BTreeMap<String, serde_json::Value> = serde_json::from_str(include_str!(
        "../../../../../standalone/retail-market/captures.json"
    ))
    .unwrap();
    let mut rows = 0;
    println!("capture,realm,lot,copper,table,key,dbc,addon,without_cap,elf,panda,dwarf");
    for name in captures.keys() {
        let market = catalog::Catalog::load(fixtures, name).unwrap();
        let manifest: serde_json::Value =
            serde_json::from_reader(File::open(fixtures.join(name).join("manifest.json")).unwrap())
                .unwrap();
        for entry in manifest["files"].as_array().unwrap() {
            let Some(realm) = entry["id"].as_u64() else {
                continue;
            };
            let (receipt, ()) = market
                .collect_owned(realm as u32, (), |_, a, rules| {
                    let Some(c) = conflicts.get(&a.item) else {
                        return;
                    };
                    let table = if c.table == "base" {
                        &regular
                    } else {
                        &supplement
                    };
                    let [elf, panda, dwarf] =
                        Wearer::ALL.map(|w| classify(&a, rules[w.index()], w, &db, table));
                    println!(
                        "{name},{realm},{},{},{},{},{},{},{},{elf},{panda},{dwarf}",
                        a.id,
                        a.buyout.unwrap(),
                        c.table,
                        c.position,
                        c.native,
                        c.extra.unwrap_or(0),
                        c.predicted
                    );
                })
                .unwrap();
            rows += receipt.rows;
        }
    }
    assert_eq!(rows, 428_022);
    eprintln!("rows={rows}");
}
