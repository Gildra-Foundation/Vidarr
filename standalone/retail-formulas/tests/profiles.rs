use retail_formulas::{loadout::from_profile, Error};
use std::collections::BTreeSet;

const ELKARDIA: &str = include_str!("../../fury-poc/hero.simc");
const MID1: &str = include_str!("../../fury-poc/inputs/MID1.simc");
const MID2: &str = include_str!("../../fury-poc/inputs/MID2.simc");

#[test]
fn three_fury_loadouts() {
    let mut base = None;
    for (profile, hero, omnium) in [(ELKARDIA, 61, 0), (MID1, 60, 0), (MID2, 60, 5)] {
        let build = from_profile(72, profile).unwrap();
        let mut ranks = BTreeSet::new();
        let mut expansion = BTreeSet::new();
        for s in &build.active {
            let t = s.talent();
            if t.tree == 6 {
                expansion.insert(t.entry);
            } else {
                if t.tree == 3 || t.tree == 4 {
                    assert_eq!(t.hero, hero);
                }
                ranks.insert((t.entry, s.rank()));
            }
        }
        assert_eq!(expansion.len(), omnium);
        assert!(ranks
            .iter()
            .any(|&(i, _)| i == if hero == 60 { 123389 } else { 123392 }));
        if hero == 60 {
            if let Some(previous) = base.replace(ranks) {
                assert_eq!(previous, base.clone().unwrap());
                assert_eq!(
                    expansion,
                    BTreeSet::from([136822, 136823, 136817, 136818, 136814])
                );
            }
        }
    }
}

#[test]
fn reject_ambiguous_or_invalid_talent_fields() {
    for field in [
        "talents=x",
        "hero_talents=foo:1",
        "spec_talents+=foo:1",
        "omnium_talents=117411:1",
        "omnium_talents=136822:0",
        "omnium_talents=136814/136824",
    ] {
        assert!(
            from_profile(72, &format!("{MID1}\n{field}")).is_err(),
            "{field}"
        );
    }
    assert_eq!(from_profile(71, MID2).err(), Some(Error::Spec));
}

#[test]
fn mid2_combat_accepts_only_the_measured_rune_selection() {
    use retail_formulas::fury::controlled::rage::SlayerTalents;
    assert!(SlayerTalents::with_mid2_runes(MID2).is_ok());
    assert!(SlayerTalents::with_mid2_runes(MID1).is_err());
    for text in [
        MID2.replace("/136814:1", ""),
        MID2.replace("136814:1", "136815:1"),
        MID2.replace("136814:1", "136814:2"),
        MID2.replace("136814:1", "136814:1/136814:1"),
    ] {
        assert!(SlayerTalents::with_mid2_runes(&text).is_err());
    }
}
