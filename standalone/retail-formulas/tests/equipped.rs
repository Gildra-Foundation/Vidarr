use retail_formulas::{
    fury::{equipped::ItemStats, Fury},
    loadout::from_profile,
};

#[test]
fn equipped_fury_snapshots() {
    let mut checks = include_str!("equipped_checks.csv").lines().skip(1);
    let mut gear = include_str!("equipped_items.csv").lines().skip(1);
    for (name, profile) in [
        ("MID1", include_str!("../../fury-poc/inputs/MID1.simc")),
        ("MID2", include_str!("../../fury-poc/inputs/MID2.simc")),
    ] {
        let tree = from_profile(72, profile).unwrap();
        let entries: Vec<_> = tree
            .active
            .iter()
            .map(|s| (s.talent().entry, s.rank()))
            .collect();
        let build = Fury::new(&entries).unwrap();
        let mut items = Vec::new();
        let mut slots = std::collections::BTreeSet::new();
        let mut plate = 0;
        for line in gear.by_ref().take(16) {
            let v: Vec<_> = line.splitn(15, ',').collect();
            assert_eq!(v[0], name);
            assert!(slots.insert(v[1]));
            if matches!(
                v[1],
                "head" | "shoulders" | "chest" | "wrists" | "hands" | "waist" | "legs" | "feet"
            ) && v[4] == "1"
            {
                plate += 1;
            }
            let n = |i: usize| v[i].parse::<f64>().unwrap();
            items.push(ItemStats {
                strength: n(7),
                ratings: [n(8), n(9), n(10), n(11)],
                armor: n(12),
                bonus_armor: n(13),
            });
        }
        assert_eq!(slots.len(), 16);
        let row = checks.next().unwrap();
        let mut row = row.split(',');
        assert_eq!(row.next(), Some(name));
        let race = row.next().unwrap();
        assert!(profile
            .lines()
            .any(|s| s.strip_prefix("race=") == Some(race)));
        let v: Vec<f64> = row.map(|s| s.parse().unwrap()).collect();
        let value = build.precombat(race, &items, plate == 8).unwrap();
        let ratings: [f64; 4] =
            std::array::from_fn(|i| items.iter().map(|item| item.ratings[i]).sum());
        assert_eq!(ratings, v[3..7]);
        let actual = [
            value.strength,
            value.armor,
            value.attack_power,
            value.crit,
            value.attack_haste,
            value.mastery,
            value.damage_versatility,
        ];
        for (x, y) in actual.into_iter().zip(v[..3].iter().chain(&v[7..])) {
            assert!((x - y).abs() < 1e-9, "{name} {x} vs {y}");
        }
    }
    assert!(checks.next().is_none() && gear.next().is_none());
}
