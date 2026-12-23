use retail_formulas::{select_build, spec};
use std::collections::BTreeSet;

fn entries(field: &str) -> BTreeSet<u32> {
    field
        .split_whitespace()
        .map(|x| x.parse().unwrap())
        .collect()
}

#[test]
fn simc_starter_grants_in_selected_trees() {
    let mut cases = BTreeSet::new();
    for line in include_str!("grants.csv").lines().skip(1) {
        let row: Vec<_> = line.split(',').collect();
        assert_eq!(row.len(), 6);
        let id = row[0].parse().unwrap();
        let tree = row[1].parse().unwrap();
        let chosen = row[2].parse().unwrap();
        assert!(cases.insert((id, tree)));
        assert!(spec(id).unwrap().heroes.contains(&tree));
        let build = select_build(id, &[(chosen, 1)]).unwrap();
        assert!(build
            .iter()
            .any(|t| t.talent().entry == chosen && t.talent().hero == tree));
        assert_eq!(row[3], "ok");
        let raw = entries(row[4]);
        let eligible = entries(row[5]);
        assert!(eligible.is_subset(&raw));
        let granted = build
            .iter()
            .map(|t| t.talent().entry)
            .filter(|&t| t != chosen)
            .collect::<BTreeSet<_>>();
        assert_eq!(granted, eligible, "spec {id} tree {tree}");
    }
    assert_eq!(cases.len(), 80);
}
