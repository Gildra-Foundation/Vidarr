use retail_formulas::{
    roster::{get, Build, Model, Role},
    spec, spell, talent, ROSTER, SPECS,
};
use std::collections::BTreeSet;

#[test]
fn roster_covers_the_manifest_and_links_only_known_data() {
    assert_eq!(ROSTER.len(), 40);
    assert_eq!(SPECS.len(), ROSTER.len());
    let mut missing = BTreeSet::new();
    let mut roles = [0; 3];
    for s in SPECS {
        let r = get(s.id).unwrap();
        roles[match r.role {
            Role::Damage => 0,
            Role::Tank => 1,
            Role::Healer => 2,
        }] += 1;
        assert!(r.profiles().any(|p| r.gear(p.name).is_ok()));
        assert!(!r.resources.is_empty() && !r.mechanic.is_empty());
        let mut known: BTreeSet<_> = s.book.iter().copied().collect();
        for &id in r.talents {
            let t = talent(id).unwrap();
            assert!(t.specs.contains(&s.id));
            known.insert(t.spell);
        }
        for id in r.anchors {
            assert!(known.contains(&id) && spell(id).is_some());
        }
        if r.actions.is_empty() {
            missing.insert(s.id);
        }
        for a in r.actions {
            assert_eq!(r.action(a.name).unwrap().candidates, a.candidates);
            for &id in a.candidates {
                assert!(known.contains(&id) && spell(id).is_some());
            }
        }
        assert_eq!(
            r.priority_rows,
            include_str!("../apl.tsv")
                .lines()
                .filter(|x| x.split('\t').next().unwrap().parse::<u16>() == Ok(s.id))
                .count()
        );
        if !matches!(s.id, 72 | 254) {
            assert_eq!(r.model(), Model::External);
            assert!(r.prepare(include_str!("marks_mid2_stock.simc")).is_none());
        }
    }
    assert_eq!(roles, [27, 6, 7]);
    assert_eq!(missing, BTreeSet::from([65, 256, 257, 264, 270, 1468]));
    assert!(get(0).is_err());
    assert!(get(63).unwrap().gear("MID2_Hunter_Marksmanship").is_err());
    assert_eq!(
        get(63).unwrap().action("fireball").unwrap().candidates,
        &[133]
    );
}
#[test]
fn supported_builds_still_require_the_exact_tree() {
    let warrior = get(72).unwrap();
    let hunter = get(254).unwrap();
    let mid1 = include_str!("../../fury-poc/inputs/MID1.simc");
    let mid2 = include_str!("../../fury-poc/inputs/MID2.simc");
    let sentinel = include_str!("marks_mid2_stock.simc");
    assert!(matches!(
        warrior.prepare(mid1),
        Some(Build::Slayer { mid2: false, .. })
    ));
    assert!(matches!(
        warrior.prepare(mid2),
        Some(Build::Slayer { mid2: true, .. })
    ));
    assert!(matches!(hunter.prepare(sentinel), Some(Build::Sentinel(_))));
    assert!(warrior.prepare(sentinel).is_none());
    assert!(hunter.prepare(mid2).is_none());
    assert!(warrior.prepare(&mid2.replace("/136814:1", "")).is_none());
    assert!(spec(254).is_some());
}
