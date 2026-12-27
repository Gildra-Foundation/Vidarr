use retail_formulas::{
    roster::{get, Role},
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
