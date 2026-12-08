//! Read a ForeverSims profile per JSON line and return one DPS sample per seed.
use forever_engine::{config::Config, data, items, paladin, spec_sim};
use serde::Deserialize;
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};
use std::io::{self, BufRead};
use std::{env, fs, path::Path};

#[derive(Deserialize)]
#[serde(untagged, deny_unknown_fields)]
enum Probe {
    Native {
        slot: String,
        stat: String,
        amount: f64,
    },
    Joint {
        slot: String,
        changes: BTreeMap<String, f64>,
    },
}

struct Bonus {
    slot: String,
    changes: BTreeMap<String, f64>,
}

impl TryFrom<Probe> for Bonus {
    type Error = String;

    fn try_from(probe: Probe) -> Result<Self, String> {
        let (slot, changes) = match probe {
            Probe::Native { slot, stat, amount } => (slot, BTreeMap::from([(stat, amount)])),
            Probe::Joint { slot, changes } => (slot, changes),
        };
        if changes.is_empty()
            || changes
                .iter()
                .any(|(s, v)| s.is_empty() || !v.is_finite() || *v == 0.0)
        {
            return Err("Expected named stats with finite nonzero amounts".into());
        }
        Ok(Self { slot, changes })
    }
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Request {
    engine: String,
    profile: Value,
    bonus: Option<Probe>,
}

fn spec_scores(
    mut profile: Value,
    bonus: Option<&Bonus>,
    catalog: &items::Catalog,
) -> Result<Value, String> {
    let rules = &data::tables().EQUIPMENT_RULES;
    let slots = profile["gear_slots"]
        .as_array()
        .ok_or("Expected gear_slots")?;
    let mut names = BTreeSet::new();
    let mut ids = Vec::new();
    let mut index = None;
    for row in slots {
        let slot = row["slot"].as_str().ok_or("Expected slot name")?;
        if rules["slots"].get(slot).is_none() || !names.insert(slot) {
            return Err(format!("Unknown or repeated slot {slot}"));
        }
        let id = row["id"].as_i64().ok_or("Expected integer item id")?;
        if id == 0 {
            continue;
        }
        if !catalog.items.contains_key(&id) {
            return Err(format!("Unknown item {id}"));
        }
        if bonus.is_some_and(|b| b.slot == slot) {
            index = Some(ids.len());
        }
        ids.push(id);
    }
    let gear = json!(ids);
    if profile.get("gear").is_some_and(|v| v != &gear) {
        return Err("The item list and occupied slots disagree".into());
    }
    profile["gear"] = gear;
    let delta = match bonus {
        Some(b) => Some((index.ok_or("Probe slot is empty or absent")?, &b.changes)),
        None => None,
    };
    let config = Config::with_gear_bonus(profile, catalog, delta)?;
    let results = spec_sim::run_range(&config, 0, config.iterations);
    let scores: Vec<_> = results
        .iter()
        .map(|r| r.total / r.duration)
        .collect();
    let mut answer =
        json!({"scores":scores, "stats":config.stats, "unresolved":config.item_effects_unresolved,
              "unresolvedSets":config.unresolved_set_bonuses});
    if config.piercing > 0 {
        let mut rolls = [0_u64; 3];
        let mut skipped = 0;
        for counts in results.iter().filter_map(|r| r.piercing.as_ref()) {
            if let Some(name) = &counts.unknown {
                return Err(format!("Unverified spell piercing event: {name}"));
            }
            for (dst, count) in rolls.iter_mut().zip(counts.rolls) {
                *dst += count;
            }
            skipped += counts.skipped;
        }
        answer["piercing"] = json!({"points":config.piercing, "rolls":rolls, "skipped":skipped});
    }
    Ok(answer)
}

fn paladin_scores(
    inputs: Value,
    bonus: Option<&Bonus>,
    catalog: &items::Catalog,
) -> Result<Value, String> {
    let spec = inputs["spec"].as_str().ok_or("Expected Paladin spec")?;
    let mut profile = paladin::preset(spec)?;
    for (field, value) in inputs.as_object().ok_or("Expected a profile object")? {
        profile[field] = value.clone();
    }
    let original = paladin::validate(&profile)?;
    let rules = &data::tables().EQUIPMENT_RULES;
    for (slot, value) in original["gear"].as_object().ok_or("Expected gear")? {
        let id = value.as_i64().ok_or("Expected integer item id")?;
        if id == 0 {
            continue;
        }
        let item = catalog
            .items
            .get(&id)
            .ok_or_else(|| format!("Unknown item {id}"))?;
        let (ui_slot, _) = rules["slots"]
            .as_object()
            .ok_or("Missing equipment rules")?
            .iter()
            .find(|(_, names)| {
                names
                    .as_array()
                    .is_some_and(|a| a.iter().any(|n| n.as_str() == Some(slot)))
            })
            .ok_or_else(|| format!("Unknown slot {slot}"))?;
        if !items::item_allowed(item, ui_slot, "Paladin", rules) {
            return Err(format!("Paladin cannot equip {id} in {slot}"));
        }
    }
    if let Some(b) = bonus {
        if original["gear"][&b.slot].as_i64().unwrap_or(0) == 0 {
            return Err("Probe slot is empty or absent".into());
        }
    }
    let delta = bonus.map(|b| (b.slot.as_str(), &b.changes));
    let (effective, gear_summary) = paladin::apply_gear_with_bonus(&original, catalog, delta)?;
    let prep = paladin::Prepared {
        original,
        effective,
        gear_summary,
    };
    let count = prep.original["iterations"]
        .as_i64()
        .ok_or("Expected iteration count")?;
    let scores: Vec<_> = paladin::run_range(&prep, 0, count)?
        .iter()
        .map(|r| r.dps)
        .collect();
    Ok(
        json!({"scores":scores, "stats":prep.gear_summary["effective_character"],
              "unresolved":prep.gear_summary["item_effects"]["unresolved"],
              "unmodeledStats":prep.gear_summary["unmodeled_totals"]}),
    )
}

fn run(line: &str, catalog: &items::Catalog) -> Result<Value, String> {
    let request: Request = serde_json::from_str(line).map_err(|e| e.to_string())?;
    let bonus = request.bonus.map(Bonus::try_from).transpose()?;
    match request.engine.as_str() {
        "spec" => spec_scores(request.profile, bonus.as_ref(), catalog),
        "paladin" => paladin_scores(request.profile, bonus.as_ref(), catalog),
        _ => Err("Unknown simulation engine".into()),
    }
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let data_dir = env::args()
        .nth(1)
        .ok_or("Pass the ForeverSims data directory")?;
    let read = |file: &str| fs::read_to_string(Path::new(&data_dir).join(file));
    let catalog = items::load_catalog(
        &read("items.json")?,
        &read("engine-items-extra.json")?,
        &read("enchants.json")?,
        &read("forever-sets.json")?,
    )?;
    for line in io::stdin().lock().lines() {
        let result = run(&line?, &catalog).unwrap_or_else(|e| json!({"error":e}));
        println!("{result}");
    }
    Ok(())
}
