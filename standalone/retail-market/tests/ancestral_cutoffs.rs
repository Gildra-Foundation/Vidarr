//! A single ambiguous stat vector must stop a Mag'har shortlist, even
//! when the item would never have reached the five highest priorities.
use retail_formulas::{
    fury::{analytical::Failure, plate},
    selection, Error,
};
use retail_market::{
    catalog::{Catalog, Wearer},
    dbc, equipment,
    intake::MAX_COPPER,
    levels,
    prepared::Prepared,
    reservations::Plan,
};
use std::{collections::BTreeMap, fs, path::Path};

const INPUTS: &str = "../../docs/gildra-engine/fury-rotation/hybrid/independent-market/inputs";

fn markets(root: &Path) -> Vec<(String, u32)> {
    let pins: BTreeMap<String, [String; 3]> =
        serde_json::from_str(include_str!("../captures.json")).unwrap();
    let mut keys = Vec::new();
    for snapshot in pins.keys() {
        let manifest: serde_json::Value =
            serde_json::from_slice(&fs::read(root.join(snapshot).join("manifest.json")).unwrap())
                .unwrap();
        for entry in manifest["files"].as_array().unwrap() {
            if let Some(realm) = entry["id"].as_u64() {
                keys.push((snapshot.clone(), u32::try_from(realm).unwrap()));
            }
        }
    }
    assert_eq!(keys.len(), 14);
    keys
}

#[test]
#[ignore = "reads all archived markets at both levels and scores every stat vector"]
fn every_ambiguous_second_rating_blocks_the_whole_market() {
    let root = Path::new("../../apps/web/tests/auction/completion/fixtures");
    let keys = markets(root);
    let db = dbc::load(Path::new("data")).unwrap();
    let levels = levels::load(Path::new("data")).unwrap();
    let kits = [
        ("eu81", 81, "human"),
        ("eu81b", 81, "dwarf"),
        ("us81", 81, "tauren"),
        ("eu90", 90, "human"),
        ("eu90b", 90, "dwarf"),
        ("us90", 90, "tauren"),
    ];
    let requests = kits.map(|(_, level, original)| {
        let name = format!("Independent-{level}-{original}");
        let text = fs::read_to_string(Path::new(INPUTS).join(format!("{name}.simc"))).unwrap();
        let input = text
            .replace(&format!("race={original}\n"), "race=maghar_orc\n")
            .replace(&name, &format!("{name}-maghar"));
        equipment::Request::parse(&input, false).unwrap()
    });
    let wearers = requests.each_ref().map(equipment::Request::wearer);
    let jobs: Vec<_> = keys
        .iter()
        .flat_map(|(name, realm)| {
            std::iter::repeat_n((name.as_str(), *realm, MAX_COPPER), kits.len())
        })
        .collect();
    let plan = Plan::for_equipment(&jobs, &wearers, &[true; 6], true, 2, 256 << 20).unwrap();
    let profiles = equipment::resolve_all(requests.into(), root, &db, &levels, &plan).unwrap();
    let mut checked = 0;
    for (name, realm) in &keys {
        let catalog = Catalog::load(root, name).unwrap();
        let prepared = Prepared::load_many(
            &catalog,
            *realm,
            MAX_COPPER,
            &db,
            &levels,
            &[Wearer::MagharOrc81, Wearer::MagharOrc90],
        )
        .unwrap();
        for ((kit, level, _), actor) in kits.into_iter().zip(&profiles) {
            assert!(actor.independent);
            assert_eq!(actor.sources.len(), 16);
            let market = &prepared[usize::from(level == 90)];
            let all = market.exhaustive_stat_only(&actor.actor, 1).unwrap();
            let candidates = all.candidates();
            let mut ties = 0;
            let mut first = None;
            assert_eq!(candidates.len(), all.unique);
            for (local, c) in candidates.iter().enumerate() {
                let ratings = c.items[0].ratings.map(|r| {
                    assert_eq!(r, f64::from(r as u32));
                    r as u32
                });
                // Independent criterion: exactly two ratings must have
                // fewer than two strictly larger values.
                let count = ratings
                    .iter()
                    .filter(|&&r| ratings.iter().filter(|&&other| other > r).count() < 2)
                    .count();
                let priority = c
                    .build
                    .static_priority(c.race, c.items, c.full_plate, c.weapons);
                if count > 2 {
                    assert_ne!(local, 0);
                    assert_eq!(priority, Err(Failure::Formula(Error::Stats)));
                    ties += 1;
                    first.get_or_insert((all.cart(local).lots, ratings));
                } else {
                    assert_eq!(count, 2);
                    assert!(priority.unwrap() > 0.);
                }
            }
            for workers in [1, 2] {
                match market.streamed_stat_only(&actor.actor, workers) {
                    Ok(screen) => {
                        assert_eq!(ties, 0);
                        assert_eq!(screen.unique, all.unique);
                        assert_eq!(screen.feasible, all.feasible);
                    }
                    Err(plate::Error::Selection(selection::Error::Candidate {
                        source: Failure::Formula(Error::Stats),
                        ..
                    })) => assert!(ties > 0),
                    Err(other) => panic!("{name} {realm} {kit}: {other:?}"),
                }
            }
            let ([head, chest], [crit, haste, mastery, vers]) = first.unwrap_or_default();
            println!("cutoff,{name},{realm},{kit},{level},{},{},{ties},{head},{chest},{crit},{haste},{mastery},{vers}",all.feasible,all.unique);
            checked += 1;
        }
    }
    assert_eq!(checked, 84);
}
