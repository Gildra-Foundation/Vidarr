//! Assemble independent stat-only inputs from authenticated auction variants.
//! The price filter governs discovery. It does not charge an equipped copy.
use flate2::read::GzDecoder;
use retail_market::{
    catalog::{Catalog, Wearer},
    dbc, equipment,
    intake::{self, MAX_COPPER, SLOT_NAMES},
    levels,
    reservations::Plan,
};
use serde_json::{json, Value};
use std::{
    array,
    collections::{BTreeMap, BTreeSet},
    fs,
    path::Path,
};

const ROOT: &str = "../../apps/web/tests/auction/completion/fixtures";
const US_TRINKETS: [u64; 2] = [1858935119, 1860679627];

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct Offer {
    id: i32,
    lot: u64,
    level: u64,
    price: u64,
}

type Pool = [Vec<Offer>; 16];

fn read(path: &Path) -> Value {
    let file = fs::File::open(path).unwrap();
    if path.extension().unwrap() == "gz" {
        serde_json::from_reader(GzDecoder::new(file)).unwrap()
    } else {
        serde_json::from_reader(file).unwrap()
    }
}

// Catalog::load authenticates the files and schema. Retain the unrestricted
// subset so every selected piece also applies to the other supported races.
fn unrestricted(fields: &[i64; 14]) -> bool {
    fields[..3] == [-1, -1, -1]
        && fields[3..8] == [0; 5]
        && matches!(fields[8], 0 | 65536)
        && fields[9] & 3 == 0
        && fields[10..12] == [0, 0]
}

fn unbound(kinds: &Value, req: &Value) -> BTreeMap<i32, [u32; 3]> {
    let mut out = BTreeMap::new();
    for (id, pair) in kinds["items"].as_object().unwrap() {
        let f = &req["items"][id];
        if pair[0].is_null() || pair[0] != pair[1] || f[0].is_null() || f[0] != f[1] {
            continue;
        }
        let fields = array::from_fn(|i| f[0][i].as_str().unwrap().parse().unwrap());
        if unrestricted(&fields) {
            out.insert(
                id.parse().unwrap(),
                serde_json::from_value(pair[0].clone()).unwrap(),
            );
        }
    }
    out
}

fn usable(kind: [u32; 3], quantity: u32, stats: [u32; 6]) -> bool {
    quantity == 1
        && (stats[0] > 0 || stats[2..].iter().any(|&v| v > 0))
        && match kind {
            [2, 1 | 5 | 6 | 8, 17] => stats[0] > 0,
            [4, 4, 1 | 3 | 5..=10 | 20] | [4, _, 2 | 11 | 12 | 16] => true,
            _ => false,
        }
}

fn pick(pool: &Pool, cheap: bool) -> Option<[Offer; 16]> {
    let mut ids = BTreeSet::new();
    let mut lots = BTreeSet::new();
    let mut selected = Vec::new();
    for options in pool {
        let choice = options
            .iter()
            .filter(|t| !ids.contains(&t.id) && !lots.contains(&t.lot))
            .min_by_key(|t| {
                if cheap {
                    (t.price, u64::MAX - t.level, t.lot)
                } else {
                    (u64::MAX - t.level, t.price, t.lot)
                }
            })?;
        ids.insert(choice.id);
        lots.insert(choice.lot);
        selected.push(*choice);
    }
    selected.try_into().ok()
}

fn materialize(
    db: &dbc::Tables,
    table: &levels::Levels,
    wearer: Wearer,
    snapshot: &str,
    realm: u32,
    items: &[Offer; 16],
) -> (Value, Value) {
    let mut slots = BTreeMap::new();
    for (slot, t) in SLOT_NAMES.into_iter().zip(items) {
        slots.insert(slot, format!("variant/{snapshot}/{realm}/{}", t.lot));
    }
    // Only the actor identity and build are inherited. Every gear line is replaced.
    let identity = match wearer.level() {
        81 => "../fury-poc/hero.simc",
        90 => "../fury-poc/inputs/MID2.simc",
        _ => unreachable!(),
    };
    let mut profile = String::new();
    for line in fs::read_to_string(identity).unwrap().lines() {
        if let Some((field, _)) = line.split_once('=') {
            if let Some(text) = slots.get(field) {
                profile.push_str(&format!("{field}={text}\n"));
                continue;
            }
        }
        profile.push_str(line);
        profile.push('\n');
    }
    let request = equipment::Request::parse(&profile, true).unwrap();
    assert_eq!(request.wearer(), wearer);
    let plan = Plan::for_equipment(
        &[(snapshot, realm, MAX_COPPER)],
        &[wearer],
        &[true],
        false,
        1,
        160 << 20,
    )
    .unwrap();
    let mut rows =
        equipment::resolve_all(vec![request], Path::new(ROOT), db, table, &plan).unwrap();
    let resolved = rows.pop().unwrap();
    assert_eq!(resolved.sources.len(), 16);
    let mut stats = [0u32; 6];
    let mut weapons = [Value::Null, Value::Null];
    let mut proof = BTreeMap::new();
    for s in &resolved.sources {
        let source = json!(s);
        let i = SLOT_NAMES
            .iter()
            .position(|&slot| source["slot"] == slot)
            .unwrap();
        let offer = items[i];
        assert_eq!(source["key"]["lot"], offer.lot);
        assert_eq!(source["item"]["id"], offer.id);
        if offer.level != 0 {
            assert_eq!(source["plain"]["level"], offer.level);
        }
        for (j, sum) in stats.iter_mut().enumerate() {
            *sum += u32::try_from(source["plain"]["stats"][j].as_u64().unwrap()).unwrap();
        }
        if i >= 14 {
            weapons[i - 14] = source["plain"]["weapon"].clone();
        }
        proof.insert(SLOT_NAMES[i], json!({"source":source,"price":offer.price}));
    }
    let c = resolved.actor.candidate();
    let [t] = c.items else { panic!() };
    assert!(c.full_plate);
    assert_eq!(
        [
            t.strength,
            t.armor,
            t.ratings[0],
            t.ratings[1],
            t.ratings[2],
            t.ratings[3]
        ],
        stats.map(f64::from)
    );
    assert_eq!(t.bonus_armor, 0.);
    for (w, values) in c.weapons.into_iter().zip(&weapons) {
        for (i, v) in [w.min, w.max, w.speed, w.dps].into_iter().enumerate() {
            assert_eq!(v, values[i].as_f64().unwrap());
        }
    }
    (
        json!({"slots":slots,"stats":stats,"weapons":weapons}),
        json!(proof),
    )
}

fn scan(db: &dbc::Tables, table: &levels::Levels, wearer: Wearer) -> Vec<Value> {
    let pins = read(Path::new("captures.json"));
    let root = Path::new(ROOT);
    let mut results = Vec::new();
    for snapshot in pins.as_object().unwrap().keys() {
        let catalog = Catalog::load(root, snapshot).unwrap();
        let folder = root.join(snapshot);
        let kinds = unbound(
            &read(&folder.join("classes.json.gz")),
            &read(&folder.join("requirements.json.gz")),
        );
        let manifest = read(&folder.join("manifest.json"));
        for file in manifest["files"].as_array().unwrap() {
            let Some(realm) = file["id"].as_u64() else {
                continue;
            };
            let realm = u32::try_from(realm).unwrap();
            let mut pool: Pool = array::from_fn(|_| Vec::new());
            let receipt = intake::collect_for(
                &catalog,
                realm,
                MAX_COPPER,
                db,
                table,
                wearer,
                |a, mask, _, plain| {
                    let Some(plain) = plain else { return };
                    let Some(&kind) = kinds.get(&a.item.id) else {
                        return;
                    };
                    let p = json!(plain);
                    if !usable(
                        kind,
                        a.quantity,
                        serde_json::from_value(p["stats"].clone()).unwrap(),
                    ) {
                        return;
                    }
                    let candidate = Offer {
                        id: a.item.id,
                        lot: a.id,
                        level: p["level"].as_u64().unwrap(),
                        price: a.buyout.unwrap(),
                    };
                    for (i, opts) in pool.iter_mut().enumerate() {
                        if mask & (1 << i) != 0 {
                            opts.push(candidate)
                        }
                    }
                },
            )
            .unwrap();
            let counts = pool.each_ref().map(Vec::len);
            let unique = pool
                .each_ref()
                .map(|options| options.iter().map(|t| t.id).collect::<BTreeSet<_>>().len());
            let independent = pick(&pool, false).is_some();
            let mut result = json!({"snapshot":snapshot,"realm":realm,"level":wearer.level(),
                "rows":receipt.receipt.rows,"digest":receipt.receipt.digest,"region":receipt.receipt.region,
                "ordinary":receipt.audit.ordinary,"lots":counts,"item_ids":unique,"all_slots_with_distinct_ids":independent});
            let (name, cheap) = match (snapshot.as_str(), realm) {
                ("eu-20261224", 1403) => (format!("eu{}", wearer.level()), false),
                ("eu-20261225-0622", 1403) => (format!("eu{}b", wearer.level()), true),
                ("us-20261225-0018", 3676) => {
                    // Pinned owned copies only. Never feed their list prices or
                    // supplemental levels to purchase discovery.
                    assert!(pool[11].is_empty() && pool[12].is_empty());
                    catalog
                        .collect_for(wearer, realm, u64::MAX, (), |_, a, r| {
                            if let Some(i) = US_TRINKETS.iter().position(|&id| a.id == id) {
                                let rule = r.unwrap();
                                assert_eq!(rule.slots, (1 << 11) | (1 << 12));
                                assert!(!rule.limited && !rule.set);
                                assert_eq!(kinds[&a.item.id], [4, 0, 12]);
                                let price = a.buyout.unwrap();
                                assert!(price > MAX_COPPER && a.quantity == 1);
                                pool[11 + i].push(Offer {
                                    id: a.item.id,
                                    lot: a.id,
                                    price,
                                    level: 0,
                                });
                            }
                        })
                        .unwrap();
                    (format!("us{}", wearer.level()), false)
                }
                _ => {
                    results.push(result);
                    continue;
                }
            };
            let picks = pick(&pool, cheap).unwrap();
            let (kit, proof) = materialize(db, table, wearer, snapshot, realm, &picks);
            result["key"] = json!(name);
            result["kit"] = kit;
            result["proof"] = proof;
            results.push(result)
        }
    }
    assert_eq!(results.len(), 14);
    results
}

fn main() {
    let data = Path::new("data");
    let db = dbc::load(data).unwrap();
    let table = levels::load(data).unwrap();
    let one = || scan(&db, &table, Wearer::BloodElf81);
    let two = || scan(&db, &table, Wearer::Dwarf90);
    let (a, b) = match std::env::args().nth(1).as_deref() {
        Some("1") => (one(), two()),
        Some("2") => std::thread::scope(|s| {
            let h = s.spawn(one);
            let b = two();
            (h.join().unwrap(), b)
        }),
        _ => panic!("expected 1 or 2"),
    };
    println!("{}", json!([a, b]));
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn requirements_must_be_unconditional_on_both_rows() {
        let mut f = [0; 14];
        f[..3].fill(-1);
        f[9] = 24576;
        assert!(unrestricted(&f));
        for n in 0..12 {
            let mut bad = f;
            bad[n] = if n < 3 { 0 } else { 1 };
            assert!(!unrestricted(&bad), "{n}");
        }
        f[9] = 2;
        assert!(!unrestricted(&f));
        f[8] = 65536;
        f[9] = 8192;
        assert!(unrestricted(&f));
        let class = json!({"items":{"4":[[4,4,1],[4,4,1]]}});
        let fields = f.map(|n| n.to_string());
        let req = json!({"items":{"4":[fields,fields]}});
        assert_eq!(unbound(&class, &req)[&4], [4, 4, 1]);
        let mut mismatch = class.clone();
        mismatch["items"]["4"][1][1] = json!(2);
        assert!(unbound(&mismatch, &req).is_empty());
        let mut mismatch = req.clone();
        mismatch["items"]["4"][1][2] = json!("0");
        assert!(unbound(&class, &mismatch).is_empty());
    }

    #[test]
    fn plate_and_two_handed_strength_weapons_only() {
        let str_ = [1, 0, 0, 0, 0, 0];
        let rating = [0, 0, 0, 5, 0, 0];
        assert!(!usable([4, 3, 7], 1, str_));
        assert!(!usable([4, 4, 7], 2, str_));
        assert!(!usable([4, 4, 7], 1, [0, 50, 0, 0, 0, 0]));
        assert!(usable([4, 4, 7], 1, str_));
        assert!(usable([4, 0, 12], 1, rating));
        assert!(!usable([2, 8, 17], 1, rating));
        assert!(!usable([2, 8, 13], 1, str_));
        assert!(!usable([2, 4, 17], 1, str_));
        assert!(usable([2, 8, 17], 1, str_));
    }

    #[test]
    fn paired_slots_cannot_reuse_lots_or_item_ids_and_order_is_stable() {
        let mut state = 0x65b31_u64;
        let mut draw = || {
            state = state.wrapping_mul(6364136223846793005).wrapping_add(1);
            state >> 32
        };
        for _ in 0..512 {
            let mut pool: Pool = array::from_fn(|i| {
                vec![Offer {
                    id: i as i32,
                    lot: 1 + i as u64,
                    level: 1,
                    price: 1,
                }]
            });
            let rows = (0..1 + draw() % 10)
                .map(|k| Offer {
                    id: 100 + (draw() % 4) as i32,
                    lot: 200 + k,
                    level: 1 + draw() % 12,
                    price: 1 + draw() % 20,
                })
                .collect::<Vec<_>>();
            pool[9] = rows.clone();
            pool[10] = rows.clone();
            for cheap in [false, true] {
                let mut expected = rows.clone();
                if cheap {
                    expected.sort_by_key(|t| (t.price, std::cmp::Reverse(t.level), t.lot))
                } else {
                    expected.sort_by_key(|t| (std::cmp::Reverse(t.level), t.price, t.lot))
                }
                let first = expected[0];
                let second = expected.iter().find(|t| t.id != first.id).copied();
                let actual = pick(&pool, cheap);
                assert_eq!(actual.map(|xs| (xs[9], xs[10])), second.map(|v| (first, v)));
                pool[9].reverse();
                pool[10].reverse();
                assert_eq!(pick(&pool, cheap), actual);
            }
            pool[10] = vec![Offer {
                id: 999,
                ..pool[9][0]
            }];
            pool[9] = vec![pool[9][0]];
            assert_eq!(pick(&pool, false), None);
        }
    }
}
