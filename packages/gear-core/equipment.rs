//! Prepare an immutable per-job catalog. Equipment, product stock and stats
//! share the same ordered instance IDs in both previews and every full window.
use super::*;
use num_bigint::BigUint;
use num_traits::ToPrimitive;
#[path = "forecast.rs"]
mod forecast;
use crate::exchange::{encode, parse, Check};
use serde::Deserialize;
use serde_json::Value;
use std::collections::{BTreeMap, BTreeSet, HashMap};
use std::sync::{
    atomic::{AtomicU64, Ordering as AtomicOrder},
    Arc, LazyLock, Mutex,
};

type Worn = (u64, u64, u64);
type Variant = (u64, u64);
type Quote = (u128, Vec<u64>);
type Offers = Vec<(u64, u64, u64)>;
type Domain = BTreeMap<usize, Vec<usize>>;
type Weights = BTreeMap<usize, f64>;
const EMPTY: Worn = (0, 0, 0);

#[derive(Deserialize)]
struct Rules {
    id: u64,
    weapons: HashMap<u64, bool>,
    armor: Vec<u64>,
    ranged: Vec<u64>,
}

#[derive(Deserialize)]
struct Character {
    rules: Rules,
    faction: u64,
    professions: Vec<u64>,
    enchanting: u64,
    dual: bool,
}

#[derive(Deserialize)]
struct Input {
    character: Character,
    budget: u64,
    original: [Worn; SLOTS],
    owned: Vec<(Worn, u64)>,
    slots: Vec<usize>,
    allowed: Option<HashMap<usize, HashSet<Variant>>>,
    drops: Vec<Variant>,
    #[serde(deserialize_with = "database")]
    db: Arc<Database>,
    effects: HashMap<u64, Value>,
    prices: HashMap<u64, Offers>,
    lots: Vec<(Variant, Offers)>,
}

#[derive(Deserialize)]
struct Database {
    items: HashMap<u64, Value>,
    suffixes: HashMap<u64, Value>,
    enchants: HashMap<u64, Vec<Value>>,
}

static CATALOGS: LazyLock<Mutex<HashMap<u64, Arc<Database>>>> =
    LazyLock::new(|| Mutex::new(HashMap::new()));
fn database<'de, D: serde::Deserializer<'de>>(
    reader: D,
) -> std::result::Result<Arc<Database>, D::Error> {
    use serde::de::Error;
    let raw = <&serde_json::value::RawValue>::deserialize(reader)?.get();
    if raw.starts_with('{') {
        return serde_json::from_str(raw)
            .map(Arc::new)
            .map_err(Error::custom);
    }
    let id = raw.parse::<u64>().map_err(Error::custom)?;
    CATALOGS
        .lock()
        .map_err(|_| Error::custom("Catalog unavailable"))?
        .get(&id)
        .cloned()
        .ok_or_else(|| Error::custom("Unknown catalog"))
}

fn present(v: &Value) -> bool {
    match v {
        Value::Null => false,
        Value::Bool(x) => *x,
        Value::Number(x) => x.as_f64() != Some(0.),
        Value::String(x) => !x.is_empty(),
        Value::Array(a) => !a.is_empty(),
        Value::Object(o) => !o.is_empty(),
    }
}
fn number(v: &Value) -> u64 {
    v.as_u64().unwrap_or_default()
}
fn contains(v: &Value, id: u64) -> bool {
    v.as_array()
        .is_some_and(|a| a.iter().any(|e| e.as_u64() == Some(id)))
}
fn any(v: &Value, keys: &[&str]) -> bool {
    keys.iter().any(|&k| present(&v[k]))
}
fn only(v: &Value, keys: &[&str]) -> bool {
    v.as_object()
        .is_none_or(|o| o.keys().all(|k| keys.contains(&k.as_str())))
}

impl Character {
    fn slots_for(&self, item: &Value) -> std::ops::Range<usize> {
        let class = &self.rules;
        let prof = number(&item["requiredProfession"]);
        let faction = number(&item["factionRestriction"]);
        if (present(&item["classAllowlist"]) && !contains(&item["classAllowlist"], class.id))
            || number(&item["reqLvl"]) > 60
            || (faction != 0 && faction != self.faction)
            || (prof != 0 && !self.professions.contains(&prof))
        {
            return 0..0;
        }
        let kind = number(&item["type"]);
        match kind {
            13 => {
                let hand = number(&item["handType"]);
                let weapon = number(&item["weaponType"]);
                let Some(&two) = class.weapons.get(&weapon) else {
                    return 0..0;
                };
                let off = self.dual || matches!(weapon, 5 | 7);
                match hand {
                    4 if !two => 0..0,
                    1 | 4 => 14..15,
                    2 => 14..if off { 16 } else { 15 },
                    3 if off => 15..16,
                    _ => 0..0,
                }
            }
            14 => {
                if class.ranged.contains(&number(&item["rangedWeaponType"])) {
                    16..17
                } else {
                    0..0
                }
            }
            _ if present(&item["armorType"])
                && !class.armor.contains(&number(&item["armorType"])) =>
            {
                0..0
            }
            11 => 10..12,
            12 => 12..14,
            1..=10 => kind as usize - 1..kind as usize,
            _ => 0..0,
        }
    }

    fn fits(&self, e: &Value, item: &Value) -> bool {
        let target = number(&item["type"]);
        let kind = number(&e["enchantType"]);
        let weapon = number(&item["weaponType"]);
        let source = number(&e["type"]);
        (target == source || contains(&e["extraTypes"], target))
            && (!present(&e["classAllowlist"]) || contains(&e["classAllowlist"], self.rules.id))
            && (number(&e["requiredProfession"]) != self.enchanting
                || self.professions.contains(&self.enchanting))
            && (kind != 1 || number(&item["handType"]) == 4)
            && (kind != 4 || weapon == 8)
            && ((kind == 5) == (weapon == 5))
            && ((kind == 2) == (weapon == 7))
            && (source != 14 || matches!(number(&item["rangedWeaponType"]), 1..=3))
    }
}

impl Input {
    fn choices(
        &self,
        quotes: &HashMap<Variant, [Option<Quote>; 2]>,
    ) -> Check<BTreeMap<usize, BTreeSet<Worn>>> {
        let mut choices = BTreeMap::new();
        for &s in &self.slots {
            if s >= SLOTS
                || choices
                    .insert(s, BTreeSet::from([self.original[s]]))
                    .is_some()
            {
                return Err("Invalid selected slots");
            }
        }
        let mut add = |w: Worn| -> Check<()> {
            let item = self.db.items.get(&w.0).ok_or("Unknown item")?;
            for s in self.character.slots_for(item) {
                if let Some(set) = choices.get_mut(&s) {
                    if self.allowed.as_ref().is_none_or(|by_slot| {
                        by_slot.get(&s).is_some_and(|a| a.contains(&(w.0, w.1)))
                    }) {
                        set.insert(w);
                    }
                }
            }
            Ok(())
        };
        for (&(base, suffix), prices) in quotes {
            if prices[0]
                .as_ref()
                .is_some_and(|q| q.0 <= self.budget as u128)
            {
                add((base, suffix, 0))?
            }
        }
        for &(item, _) in &self.owned {
            add(item)?
        }
        if choices.get(&14).is_some_and(|items| {
            items.iter().any(|w| {
                self.db
                    .items
                    .get(&w.0)
                    .is_some_and(|item| item["handType"] == 4)
            })
        }) {
            if let Some(off) = choices.get_mut(&15) {
                off.insert(EMPTY);
            }
        }
        let mut valid = HashMap::new();
        if !self.effects.is_empty() {
            for items in choices.values_mut() {
                for (id, suffix, _) in items.clone() {
                    if id == 0 {
                        continue;
                    }
                    let effects = valid.entry(id).or_insert_with(|| {
                        self.effects
                            .iter()
                            .filter(|(p, e)| {
                                self.prices[p][0].0 <= self.budget
                                    && self.character.fits(e, &self.db.items[&id])
                            })
                            .map(|(_, e)| number(&e["effectId"]))
                            .collect::<Vec<_>>()
                    });
                    items.extend(effects.iter().map(|&effect| (id, suffix, effect)));
                }
            }
        }
        Ok(choices)
    }
}

#[derive(Default)]
struct Stats {
    values: Vec<(usize, f64)>,
    plain: bool,
    calibrate: bool,
    set: bool,
    ring: bool,
}
impl Stats {
    fn add(&mut self, i: usize, x: f64) {
        if let Some((_, v)) = self.values.iter_mut().find(|r| r.0 == i) {
            *v += x
        } else {
            self.values.push((i, x))
        }
    }
    fn get(&self, i: usize) -> f64 {
        self.values.iter().find(|r| r.0 == i).map_or(0., |r| r.1)
    }
    fn load(input: &Input, w: Worn) -> Check<Self> {
        if w == EMPTY {
            return Ok(Self {
                plain: true,
                calibrate: true,
                ring: true,
                ..Self::default()
            });
        }
        let item = &input.db.items[&w.0];
        let base = &item["scalingOptions"]["0"];
        let suffix = if w.1 == 0 {
            &Value::Null
        } else {
            input.db.suffixes.get(&w.1).ok_or("Unknown random suffix")?
        };
        let simple = !any(
            item,
            &[
                "itemEffects",
                "procRate",
                "setId",
                "setName",
                "areaTypes",
                "mobTypes",
                "pseudoStats",
                "weaponSkills",
            ],
        ) && only(base, &["ilvl", "stats", "randPropPoints"])
            && only(suffix, &["id", "name", "stats"]);
        let passive = simple && !present(&item["creatureFamilies"]);
        let mut out = Self {
            plain: w.2 == 0 && passive,
            calibrate: passive,
            set: any(item, &["setId", "setName"]),
            ring: w.2 == 0 && simple && item["type"] == 11,
            ..Self::default()
        };
        if let Some(stats) = base["stats"].as_object() {
            for (k, v) in stats {
                out.add(
                    k.parse().map_err(|_| "Invalid stat index")?,
                    v.as_f64().ok_or("Invalid item stat")?,
                );
            }
        }
        if let Some(stats) = suffix["stats"].as_array() {
            let points = base["randPropPoints"]
                .as_f64()
                .ok_or("Unknown random property points")?;
            for (i, v) in stats.iter().enumerate().filter(|(_, v)| present(v)) {
                let n = v.as_f64().ok_or("Invalid suffix")? * points;
                out.add(i, ((n.abs() + 5000.) / 10000.).floor().copysign(n));
            }
        }
        if w.2 != 0 {
            let effect = input
                .db
                .enchants
                .get(&w.2)
                .and_then(|list| list.iter().find(|e| input.character.fits(e, item)))
                .ok_or("Invalid enchant")?;
            let mut active = false;
            if let Some(stats) = effect["stats"].as_array() {
                for (i, v) in stats.iter().enumerate().filter(|(_, v)| present(v)) {
                    active = true;
                    out.add(i, v.as_f64().ok_or("Invalid enchant stat")?);
                }
            }
            out.calibrate &= active
                && !any(
                    effect,
                    &[
                        "enchantEffects",
                        "procKind",
                        "procRate",
                        "weaponDamage",
                        "pseudoStats",
                    ],
                );
        }
        Ok(out)
    }
}

struct Prepared {
    seen: std::sync::OnceLock<HashSet<Gear>>,
    forecast: std::sync::OnceLock<forecast::Forecast>,
    budget: u64,
    original: Gear,
    rows: Vec<f64>,
    prices: Vec<f64>,
    stats: Vec<Stats>,
    all: BTreeMap<usize, Vec<f64>>,
    own: BTreeMap<usize, Vec<f64>>,
    quotes: Vec<[Option<Quote>; 2]>,
    products: Vec<Vec<Supply>>,
    shared: bool,
}
impl Prepared {
    fn market(&self, own: bool) -> Market<'_> {
        let domains = if own { &self.own } else { &self.all };
        Market {
            budget: self.budget,
            shared: self.shared,
            offers: &self.products,
            original: self.original,
            rows: &self.rows,
            prices: &self.prices,
            domains: domains
                .iter()
                .map(|(&slot, v)| (slot, v.as_slice()))
                .collect(),
        }
    }

    fn build(input: Input, packed: &[u8]) -> Check<(Self, Vec<Worn>, Domain)> {
        if input.budget >= (1 << 53) - 1 || input.slots.is_empty() {
            return Err("Invalid search limits");
        }
        let mut prices = crate::auction::prices(packed)?;
        for (v, lots) in &input.lots {
            if !lots.is_empty() {
                let (one, two) = crate::auction::cheapest(lots);
                prices.insert(*v, [Some(one), two]);
            }
        }
        for &v in &input.drops {
            prices.insert(v, [Some((0, vec![])), Some((0, vec![]))]);
        }
        let options = input.choices(&prices)?;
        let mut all = BTreeSet::from([EMPTY]);
        all.extend(input.original);
        all.extend(options.values().flatten().copied());
        let items: Vec<_> = all.into_iter().collect();
        let ids: HashMap<_, _> = items.iter().enumerate().map(|(i, &w)| (w, i)).collect();
        let domains: Domain = options
            .iter()
            .map(|(&s, v)| (s, v.iter().map(|w| ids[w]).collect()))
            .collect();
        let mut out = Self {
            forecast: Default::default(),
            seen: Default::default(),
            original: input.original.map(|w| ids[&w]),
            budget: input.budget,
            rows: Vec::with_capacity(FIELDS * items.len()),
            prices: vec![],
            stats: Vec::with_capacity(items.len()),
            all: BTreeMap::new(),
            own: BTreeMap::new(),
            quotes: vec![],
            products: vec![],
            shared: false,
        };
        for (&s, choices) in &domains {
            let original = input.original[s];
            out.all
                .insert(s, choices.iter().map(|&i| i as f64).collect());
            out.own.insert(
                s,
                choices
                    .iter()
                    .filter(|&&i| items[i].0 == original.0 && items[i].1 == original.1)
                    .map(|&i| i as f64)
                    .collect(),
            );
        }
        let owned: HashMap<_, _> = input.owned.iter().copied().collect();
        let mut stock = HashMap::new();
        for &((base, suffix, _), n) in &input.owned {
            *stock.entry((base, suffix)).or_insert(0u64) += n
        }
        let mut variants = HashMap::new();
        let mut groups = HashMap::new();
        let mut supplies = HashSet::new();
        let mut keys = HashMap::new();
        let cap = input.budget + 1;
        for &w in &items {
            let v = (w.0, w.1);
            let variant = *variants.entry(v).or_insert_with(|| {
                out.quotes.push(prices.remove(&v).unwrap_or_default());
                out.quotes.len() - 1
            });
            let quote = |n: usize| {
                out.quotes[variant][n]
                    .as_ref()
                    .map_or(-1., |q| q.0.min(cap as u128) as f64)
            };
            let item = input.db.items.get(&w.0).unwrap_or(&Value::Null);
            let scale = &item["scalingOptions"]["0"];
            let special = any(item, &["itemEffects", "setId", "procRate"]);
            let product = if w.2 == 0 {
                0
            } else {
                let products = keys.entry((w.0, w.2)).or_insert_with(|| {
                    let mut keys = input
                        .effects
                        .iter()
                        .filter(|(_, e)| {
                            number(&e["effectId"]) == w.2 && input.character.fits(e, item)
                        })
                        .map(|(&k, _)| k)
                        .collect::<Vec<_>>();
                    keys.sort_unstable();
                    keys
                });
                if products.is_empty() {
                    0
                } else if let Some(&group) = groups.get(products) {
                    group
                } else {
                    let mut offers = vec![];
                    for &key in products.iter() {
                        if !supplies.insert(key) {
                            out.shared = true;
                        }
                        offers.extend(input.prices[&key].iter().map(|&(p, id, q)| (p, id, q, key)));
                    }
                    offers.sort_unstable();
                    let mut units = [-1.; SLOTS];
                    let mut count = 0;
                    for &(p, _, q, _) in &offers {
                        let n = (q as usize).min(SLOTS - count);
                        units[count..count + n].fill(p.min(cap) as f64);
                        count += n;
                        if count == SLOTS {
                            break;
                        }
                    }
                    out.prices.extend(units);
                    out.products.push(offers);
                    groups.insert(products.clone(), out.products.len());
                    out.products.len()
                }
            };
            let row: [f64; FIELDS] = [
                w.0 as f64,
                present(&item["unique"]) as u8 as f64,
                number(&item["limitCategory"]) as f64,
                (item["handType"] == 4) as u8 as f64,
                *owned.get(&w).unwrap_or(&0) as f64,
                variant as f64,
                *stock.get(&v).unwrap_or(&0) as f64,
                quote(0),
                quote(1),
                (w.2 != 0) as u8 as f64,
                product as f64,
                if special {
                    scale["ilvl"].as_f64().unwrap_or_default()
                } else {
                    -1.
                },
                scale["unroundedDps"].as_f64().unwrap_or_default(),
            ];
            out.rows.extend(row);
            out.stats.push(Stats::load(&input, w)?);
        }
        Ok((out, items, domains))
    }

    fn fields(&self) -> BTreeSet<usize> {
        self.all
            .values()
            .flatten()
            .flat_map(|&id| &self.stats[id as usize].values)
            .filter_map(|&(i, v)| (v != 0.).then_some(i))
            .collect()
    }

    fn ranges(&self, weights: Weights) -> Vec<(usize, f64, f64)> {
        let mut spans = BTreeMap::new();
        for (&s, values) in self.all.range(..14) {
            let base = &self.stats[self.original[s]];
            let mut limits = HashMap::new();
            for &(i, v) in &base.values {
                limits.insert(i, (v, v));
            }
            let mut count = 0usize;
            let mut appeared = HashMap::new();
            for &id in values {
                let stat = &self.stats[id as usize];
                if id as usize == self.original[s] || !stat.calibrate {
                    continue;
                }
                count += 1;
                for &(i, v) in &stat.values {
                    *appeared.entry(i).or_insert(0usize) += 1;
                    let pair = limits.entry(i).or_insert((0., 0.));
                    pair.0 = pair.0.min(v);
                    pair.1 = pair.1.max(v);
                }
            }
            for (i, (mut lo, mut hi)) in limits {
                if !weights.contains_key(&i) {
                    continue;
                }
                if appeared.get(&i).copied().unwrap_or(0) < count {
                    lo = lo.min(0.);
                    hi = hi.max(0.);
                }
                let original = base.get(i);
                let (a, b) = spans.entry(i).or_insert((0., 0.));
                *a += lo - original;
                *b += hi - original;
            }
        }
        let mut axes: Vec<_> = spans
            .into_iter()
            .filter(|(_, p)| p.0 < p.1)
            .map(|(i, (a, b))| (i, a, b))
            .collect();
        let impact = |&(i, a, b): &(usize, f64, f64)| weights[&i].abs() * (b - a);
        axes.sort_by(|a, b| desc(impact(a), impact(b)));
        axes
    }
}

#[derive(Deserialize)]
struct Beam {
    args: Vec<f64>,
    own: bool,
    indices: Vec<usize>,
    weights: Weights,
}

impl Beam {
    fn compile(&mut self, job: &Prepared) -> Check<()> {
        if self.args.len() < 5
            || self.indices.len() > MAX_AXES
            || self.args[2] != self.indices.len() as f64
        {
            return Err("Invalid model dimensions");
        }
        let compensated = self.args[1] != 0.;
        let mut weights = [0.; 64];
        for (&i, &weight) in &self.weights {
            *weights.get_mut(i).ok_or("Unknown stat")? = weight
        }
        self.args
            .reserve(job.stats.len() * (self.indices.len() + 1));
        for row in &job.stats {
            self.args.push(Model::total(
                compensated,
                row.values
                    .iter()
                    .map(|&(i, v)| weights.get(i).copied().unwrap_or_default() * v),
            ));
            self.args.extend(self.indices.iter().map(|&i| row.get(i)));
        }
        Ok(())
    }
}

// Use process-local, non-reused integer keys rather than exposing pointers to
// the worker. Window execution holds its own Arc, never the registry lock.
static NEXT: AtomicU64 = AtomicU64::new(1);
static JOBS: LazyLock<Mutex<HashMap<u64, Arc<Prepared>>>> =
    LazyLock::new(|| Mutex::new(HashMap::new()));
fn lookup(id: u64) -> Check<Arc<Prepared>> {
    JOBS.lock()
        .map_err(|_| "Registry unavailable")?
        .get(&id)
        .cloned()
        .ok_or("Closed market")
}
pub fn dispatch(op: u32, config: &[u8], data: &[u8]) -> Check<Vec<u8>> {
    if op == 7 {
        let db: Database = parse(data)?;
        let id = NEXT.fetch_add(1, AtomicOrder::Relaxed);
        CATALOGS
            .lock()
            .map_err(|_| "Catalog unavailable")?
            .insert(id, Arc::new(db));
        return encode(&id);
    }
    if op == 8 {
        let id: u64 = parse(config)?;
        CATALOGS
            .lock()
            .map_err(|_| "Catalog unavailable")?
            .remove(&id);
        return encode(&());
    }
    if op == 2 {
        let (job, items, domains) = Prepared::build(parse(config)?, data)?;
        let id = NEXT.fetch_add(1, AtomicOrder::Relaxed);
        if id >= 1 << 53 {
            return Err("Job ID overflow");
        }
        let size = |domain: &BTreeMap<usize, Vec<f64>>| {
            domain
                .values()
                .fold(BigUint::from(1u8), |n, v| n * v.len())
                .to_string()
        };
        let reply = encode(&(
            id,
            items,
            domains,
            job.fields(),
            size(&job.all),
            size(&job.own),
        ))?;
        JOBS.lock()
            .map_err(|_| "Registry unavailable")?
            .insert(id, Arc::new(job));
        return Ok(reply);
    }
    let id = parse(config)?;
    if op == 3 {
        JOBS.lock().map_err(|_| "Registry unavailable")?.remove(&id);
        return encode(&());
    }
    let job = lookup(id)?;
    match op {
        4 => {
            let mut beam: Beam = parse(data)?;
            beam.compile(&job)?;
            let model = Model::read(&beam.args, job.stats.len()).map_err(|_| "Invalid preview")?;
            if model.limit > 65536 {
                return Err("Preview too large");
            }
            let mut out = vec![0.; model.limit * SLOTS];
            let n = quick(&job.market(beam.own), &model, &mut out)
                .map_err(|_| "Invalid beam search")?;
            encode(&out[..n].iter().map(|v| *v as usize).collect::<Vec<_>>())
        }
        5 => encode(&job.ranges(parse(data)?)),
        6 => job.receipts(parse(data)?),
        12 => forecast::install(&job, data),
        13 => forecast::preview(&job, parse(data)?),
        14 => forecast::screen(&job, data),
        15 => forecast::swaps::preview(&job, data),
        16 => forecast::swaps::refine(&job, data),
        17 => forecast::swaps::canonical(&job, data),
        19 => job.resume(data),
        20 => {
            let (a, b): (Vec<Gear>, Vec<Gear>) = parse(data)?;
            let mut rows = vec![];
            let mut seen = HashSet::new();
            for i in 0..a.len().max(b.len()) {
                for &g in [a.get(i), b.get(i)].into_iter().flatten() {
                    if seen.insert(g) {
                        rows.push(g)
                    }
                }
            }
            encode(&rows)
        }
        _ => Err("Unknown market operation"),
    }
}
pub fn window(data: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    let [id, own] = data else { return Err(()) };
    let job = lookup(integer(*id)?).map_err(|_| ())?;
    full(&job.market(*own != 0.), args, out)
}

impl Prepared {
    fn receipts(&self, gears: Vec<Gear>) -> Check<Vec<u8>> {
        let market = self.market(false);
        let mut rows = Vec::with_capacity(gears.len());
        for g in gears {
            let in_scope = g.iter().enumerate().all(|(s, &i)| {
                i == self.original[s]
                    || self
                        .all
                        .get(&s)
                        .is_some_and(|ids| ids.binary_search_by(|x| (*x as usize).cmp(&i)).is_ok())
            });
            if !in_scope || !market.valid(&g) {
                rows.push((false, None));
                continue;
            }
            let mut bill = Payment::default();
            let Some(price) = market.settle(&g, Some(&mut bill)) else {
                rows.push((true, None));
                continue;
            };
            let mut ids = Vec::new();
            for (variant, n) in bill.items {
                ids.extend(
                    &self.quotes[variant][n - 1]
                        .as_ref()
                        .ok_or("Missing physical quote")?
                        .1,
                );
            }
            let equipment_ids = ids.clone();
            ids.extend(bill.lines.iter().map(|line| line.0));
            ids.sort_unstable();
            let mut changes = Vec::new();
            for (s, &id) in g.iter().enumerate() {
                if id == self.original[s] {
                    continue;
                }
                if id == 0 {
                    changes.push((s, "remove"));
                    continue;
                }
                let row = market.row(id);
                let variant = row[VARIANT] as usize;
                // The original instance is retained first. Credit any other
                // exact copies, then reuse surplus bases only for paid enchants.
                let pending = (s..SLOTS).filter(|&j| g[j] == id).count();
                let unchanged = (0..s)
                    .filter(|&j| g[j] == id && self.original[j] == id)
                    .count();
                let spare = bill.spare.entry(variant).or_default();
                let source = if pending + unchanged <= row[OWNED] as usize {
                    "owned"
                } else if row[ENCHANT] != 0. && *spare > 0 {
                    *spare -= 1;
                    "owned"
                } else if row[ONE] == 0. {
                    "loot"
                } else {
                    "market"
                };
                changes.push((s, source));
            }
            rows.push((true, Some((price, ids, bill.lines, changes, equipment_ids))));
        }
        encode(&rows)
    }
}

#[derive(Deserialize)]
struct Inventory {
    equipped: bool,
    rows: Vec<(u64, Value, Value, Option<usize>)>,
    #[serde(deserialize_with = "database")]
    db: Arc<Database>,
}

/// The exporter omits slots on loose bag items. Unlike an already equipped
/// instance, a loose item must resolve to one specific scaling/suffix variant.
pub fn admit(config: &[u8], data: &[u8]) -> Check<Vec<u8>> {
    let who: Character = parse(config)?;
    let Inventory { equipped, rows, db } = parse(data)?;
    let mut result = vec![];
    let mut groups = HashSet::new();
    let mut unique = HashSet::new();
    let mut two_hand = false;
    let mut off = false;
    let mut valid = true;
    for (id, bonuses, enchant, slot) in rows {
        if equipped && id == 0 {
            result.push(None);
            continue;
        }
        let Some(item) = db.items.get(&id) else {
            result.push(None);
            continue;
        };
        if !equipped
            && item["scalingOptions"]
                .as_object()
                .is_none_or(|m| m.len() != 1 || !m.contains_key("0"))
        {
            result.push(None);
            continue;
        }
        let suffix = match bonuses.as_array().map(|x| x.as_slice()) {
            Some([]) if equipped || !present(&item["randomSuffixOptions"]) => 0,
            Some([v])
                if number(v) > 0
                    && db.suffixes.contains_key(&number(v))
                    && contains(&item["randomSuffixOptions"], number(v)) =>
            {
                number(v)
            }
            _ => {
                result.push(None);
                continue;
            }
        };
        let effect = enchant.as_u64().ok_or("Invalid equipped item")?;
        let slots = who.slots_for(item);
        if slots.is_empty() || slot.is_some_and(|s| !slots.contains(&s)) {
            result.push(None);
            continue;
        }
        if effect != 0
            && db
                .enchants
                .get(&effect)
                .is_none_or(|effects| !effects.iter().any(|e| who.fits(e, item)))
        {
            if equipped {
                return encode(&(false, vec![(id, suffix, effect)], slot));
            }
            result.push(None);
            continue;
        }
        if equipped {
            if slot == Some(14) {
                two_hand = item["handType"] == 4
            }
            if slot == Some(15) {
                off = true
            }
            let group = number(&item["limitCategory"]);
            if (present(&item["unique"]) && !unique.insert(id))
                || (group != 0 && !groups.insert(group))
            {
                valid = false
            }
        }
        result.push(Some((id, suffix, effect)));
    }
    encode(&(valid && !(two_hand && off), result, None::<usize>))
}

impl Prepared {
    fn resume(&self, data: &[u8]) -> Check<Vec<u8>> {
        let (offset, limit, own, preview): (String, usize, bool, Option<HashSet<Gear>>) =
            parse(data)?;
        if let Some(keys) = preview {
            if own || keys.iter().flatten().any(|&v| v >= self.stats.len()) {
                return Err("Invalid preview keys");
            }
            self.seen
                .set(keys)
                .map_err(|_| "Preview already registered")?;
        }
        let m = self.market(own);
        if !(1..=256).contains(&limit) || offset.len() > 512 {
            return Err("Invalid search limits");
        }
        let start = offset
            .parse::<BigUint>()
            .map_err(|_| "Invalid search offset")?;
        let mut position = start.clone();
        let mut args = vec![limit as f64];
        for (_, values) in m.domains.iter().rev() {
            let width = values.len() as u64;
            args.push((&position % width).to_u64().ok_or("Invalid radix")? as f64);
            position /= width;
        }
        if position != BigUint::default() {
            return Err("Search offset outside market");
        }
        args[1..].reverse();
        let first = 1 + 2 * m.domains.len();
        let mut out = vec![0.; first + limit * SLOTS];
        let count =
            traverse(&m, &args, &mut out, self.seen.get()).map_err(|_| "Invalid search window")?;
        let (mut invalid, mut expensive) = (BigUint::default(), BigUint::default());
        for (i, (_, values)) in m.domains.iter().enumerate() {
            invalid = invalid * values.len() + out[1 + 2 * i] as u64;
            expensive = expensive * values.len() + out[2 + 2 * i] as u64;
        }
        let gears: Vec<Gear> = out[first..count]
            .chunks_exact(SLOTS)
            .map(|row| std::array::from_fn(|i| row[i] as usize))
            .collect();
        let end = &start + &invalid + &expensive + out[0] as u64 + gears.len();
        if end <= start {
            return Err("Cursor did not advance");
        }
        encode(&(
            end.to_string(),
            gears,
            invalid.to_string(),
            expensive.to_string(),
        ))
    }
}
