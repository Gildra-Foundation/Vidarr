//! Offline comparison only. The prediction binaries never open archive.csv.
use retail_formulas::loadout::{decode_simc, from_profile};

#[test]
fn every_predicted_rank_matches_the_separately_exported_tree() {
    let dir = std::path::Path::new(env!("CARGO_MANIFEST_DIR"))
        .join("../../docs/gildra-engine/fury-rotation/hybrid/slayer-static");
    let forecasts = std::fs::read_to_string(dir.join("predictions.csv")).unwrap();
    let archive = std::fs::read_to_string(dir.join("archive.csv")).unwrap();
    assert_eq!(forecasts.lines().count(), 47);
    assert_eq!(archive.lines().count(), 47);
    for (prediction, control) in forecasts.lines().zip(archive.lines()).skip(1) {
        let p = prediction.split(',').collect::<Vec<_>>();
        let q = control.split(',').collect::<Vec<_>>();
        assert_eq!(&p[..4], &q[..4]);
        let build = if q[0] == "pandaren" {
            assert_eq!(q[7], "MID1");
            from_profile(72, include_str!("../../fury-poc/inputs/MID1.simc")).unwrap()
        } else {
            decode_simc(72, q[7]).unwrap()
        };
        let mut entries: Vec<_> = build
            .active
            .iter()
            .filter(|s| matches!(s.talent().tree, 1..=3))
            .map(|s| (s.talent().entry, s.rank()))
            .collect();
        entries.sort_unstable();
        let label = entries
            .iter()
            .map(|(id, r)| format!("{id}@{r}"))
            .collect::<Vec<_>>()
            .join(" ");
        assert_eq!(p[7], label, "{:?}", &q[..4]);
    }
}
