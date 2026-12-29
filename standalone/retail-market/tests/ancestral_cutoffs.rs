//! Check every real Mag'har equipment vector against independently chosen
//! rating pairs and three ordinary static-priority evaluations.
use retail_formulas::fury::rotation::hybrid::Candidate;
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

fn reference(
    candidate: &Candidate<'_>,
    ratings: [u32; 4],
    level: u8,
) -> (f64, [usize; 4], Option<f64>) {
    // Rank by the number of strictly higher ratings plus earlier equals.
    // No sorting or Mag'har action is used in this reference.
    let mut order = [usize::MAX; 4];
    for i in 0..4 {
        let rank = (0..4)
            .filter(|&j| ratings[j] > ratings[i] || (ratings[j] == ratings[i] && j < i))
            .count();
        assert_eq!(order[rank], usize::MAX);
        order[rank] = i;
    }
    let score = |slot: Option<usize>| {
        let mut item = candidate.items[0];
        // M70 gives Mag'har three more base strength than Pandaren.
        item.strength += 3.;
        if let Some(slot) = slot {
            item.ratings[slot] += match level {
                81 => 69.,
                90 => 224.,
                _ => unreachable!(),
            };
        }
        candidate
            .build
            .static_priority("pandaren", &[item], candidate.full_plate, candidate.weapons)
            .unwrap()
    };
    let base = score(None);
    let primary = score(Some(order[0]));
    let expected = (14. * base + primary + score(Some(order[1]))) / 16.;
    let alternative = (ratings[order[1]] == ratings[order[2]])
        .then(|| (14. * base + primary + score(Some(order[2]))) / 16.);
    (expected, order, alternative)
}

#[test]
#[ignore = "reads all archived markets at both levels and scores every stat vector"]
fn all_ratings_use_the_pinned_tie_order_and_keep_the_same_shortlist() {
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
            let mut distinct = 0;
            let mut scores = Vec::with_capacity(all.unique);
            let mut max_error = 0f64;
            assert_eq!(candidates.len(), all.unique);
            for (local, c) in candidates.iter().enumerate() {
                let ratings = c.items[0].ratings.map(|r| {
                    assert_eq!(r, f64::from(r as u32));
                    r as u32
                });
                let (expected, order, alternative) = reference(c, ratings, level);
                let actual = c
                    .build
                    .static_priority(c.race, c.items, c.full_plate, c.weapons)
                    .unwrap();
                assert!(expected > 0. && actual > 0.);
                let error = (expected - actual).abs() / expected;
                assert!(
                    error < 1e-12,
                    "{name} {realm} {kit} {local} {ratings:?} {actual} {expected}"
                );
                max_error = max_error.max(error);
                if let Some(other) = alternative {
                    assert_ne!(local, 0);
                    ties += 1;
                    distinct += usize::from((other - expected).abs() > 1e-10 * expected);
                    let [head, chest] = all.cart(local).lots;
                    let [crit, haste, mastery, vers] = ratings;
                    let [a, b, c, _] = order;
                    println!("pair,{name},{realm},{kit},{local},{head},{chest},{crit},{haste},{mastery},{vers},{a},{b},{c},{actual},{expected},{other}");
                    first.get_or_insert((all.cart(local).lots, ratings));
                }
                scores.push((actual, alternative.is_some()));
            }
            let mut top = (1..all.unique).collect::<Vec<_>>();
            top.sort_by(|&a, &b| scores[b].0.total_cmp(&scores[a].0));
            top.truncate(5);
            let expected: Vec<_> = top.iter().map(|&i| (i, all.cart(i), scores[i].0)).collect();
            for workers in [1, 2] {
                let streamed = market.streamed_stat_only(&actor.actor, workers).unwrap();
                assert_eq!(
                    (streamed.feasible, streamed.unique),
                    (all.feasible, all.unique)
                );
                let screen = streamed.screen().unwrap();
                let actual = screen
                    .predictions()
                    .map(|(i, s)| (streamed.id(i), streamed.cart(i), s))
                    .collect::<Vec<_>>();
                assert_eq!(actual, expected);
            }
            let in_top = top.iter().filter(|&&i| scores[i].1).count();
            let top_ids = top
                .iter()
                .map(|i| i.to_string())
                .collect::<Vec<_>>()
                .join(" ");
            let ([head, chest], [crit, haste, mastery, vers]) = first.unwrap_or_default();
            println!("ordered,{name},{realm},{kit},{level},{},{},{ties},{head},{chest},{crit},{haste},{mastery},{vers},{distinct},{in_top},{max_error:e},{top_ids}",all.feasible,all.unique);
            checked += 1;
        }
    }
    assert_eq!(checked, 84);
}
