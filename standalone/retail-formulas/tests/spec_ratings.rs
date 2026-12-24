use retail_formulas::{ratings::Ratings, spec, SPECS};
use std::collections::BTreeSet;

// Remove only the rating contribution from each independent snapshot.
// The residual class passives should agree at both gear levels.
fn residual(row: &str, expected_input: u32) -> (u16, [f64; 8]) {
    let mut fields = row.split(',');
    let id = fields.next().unwrap().parse().unwrap();
    let name = fields.next().unwrap();
    assert_eq!(spec(id).unwrap().name, name);
    assert_eq!(
        fields.next().unwrap().parse::<u32>().unwrap(),
        expected_input
    );
    let s: Vec<f64> = fields.map(|v| v.parse().unwrap()).collect();
    assert_eq!(s.len(), 12);
    let b = Ratings {
        crit: s[0],
        haste: s[1],
        versatility: s[2],
        leech: s[3],
        ..Default::default()
    }
    .convert([1.; 4])
    .unwrap();
    (
        id,
        [
            s[4] - b.crit,
            s[5] - b.crit,
            s[6] * (1. + b.haste),
            s[7] * (1. + b.haste),
            s[8] - b.damage_versatility,
            s[9] - b.healing_versatility,
            s[10] - b.mitigation_versatility,
            s[11] - b.leech,
        ],
    )
}

#[test]
fn paired_live_ratings_for_every_spec() {
    let mut seen = BTreeSet::new();
    let mut failures = Vec::new();
    let mut rows = include_str!("spec_ratings.csv").lines().skip(1);
    let mut skipped = BTreeSet::new();
    while let Some(low) = rows.next() {
        if let Some(fields) = low.strip_suffix(",unsupported") {
            let (id, name) = fields.split_once(',').unwrap();
            let id = id.parse().unwrap();
            assert_eq!(spec(id).unwrap().name, name);
            assert!(skipped.insert(id));
            continue;
        }
        let (id, base) = residual(low, 311);
        let (other, high) = residual(rows.next().unwrap(), 1937);
        assert_eq!(id, other);
        assert!(seen.insert(id));
        for (i, (a, b)) in base.into_iter().zip(high).enumerate() {
            if !((a - b).abs() < 1e-12) {
                failures.push((id, i, a, b));
            }
        }
    }
    assert_eq!(skipped, BTreeSet::from([65, 270]));
    assert!(seen.is_disjoint(&skipped));
    seen.extend(skipped);
    assert_eq!(seen, SPECS.iter().map(|s| s.id).collect());
    assert!(failures.is_empty(), "{failures:?}");
}
