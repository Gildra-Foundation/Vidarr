use retail_formulas::{stock::profile, SLOT_NAMES, STOCK};
use std::collections::BTreeSet;

#[test]
fn profiles_match_independent_gear_logs() {
    let mut rows = include_str!("stock_totals.tsv").lines();
    assert_eq!(rows.next(), Some("# 18428cd 90"));
    assert_eq!(rows.next().unwrap().split('\t').count(), 48);
    let mut names = BTreeSet::new();
    let mut specs = BTreeSet::new();
    let mut blocked = Vec::new();
    for row in rows {
        let mut cols = row.split('\t');
        let name = cols.next().unwrap();
        assert!(names.insert(name));
        let p = profile(name).unwrap();
        assert_eq!(p.spec, cols.next().unwrap().parse::<u16>().unwrap());
        match p.gear() {
            Ok(g) => {
                assert_eq!(
                    g.totals().as_slice(),
                    cols.map(|x| x.parse::<i32>().unwrap()).collect::<Vec<_>>(),
                    "{name}"
                );
                assert_eq!(g.items().count(), p.items.len());
                specs.insert(p.spec);
            }
            Err(_) => {
                let bad: Vec<_> = p
                    .items
                    .iter()
                    .filter(|x| !x.tuning_known)
                    .map(|x| x.id)
                    .collect();
                assert_eq!(bad, [271473]);
                blocked.push(name);
            }
        }
    }
    assert_eq!(
        blocked,
        ["MID2_Death_Knight_Frost", "MID2_Death_Knight_Frost_Rider"]
    );
    assert_eq!(names.len(), STOCK.len());
    assert_eq!(names.len(), 102);
    assert_eq!(specs.len(), 40);
}

#[test]
fn swaps_are_reversible_and_spec_bound() {
    let mut changed = 0;
    for from in STOCK {
        let Ok(start) = from.gear() else { continue };
        for to in STOCK {
            for (old, new) in from.items.iter().zip(to.items) {
                let next = start.replaced(new);
                if old.spec != new.spec || !new.tuning_known {
                    assert!(next.is_err());
                } else if let Ok(gear) = next {
                    let back = gear.replaced(old).unwrap();
                    assert_eq!(back.totals(), start.totals());
                    changed += usize::from(start.totals() != gear.totals());
                } else {
                    assert!(start
                        .items()
                        .any(|x| x.slot != new.slot && x.id == new.id && (x.unique || new.unique)));
                }
            }
        }
    }
    assert!(changed > 1000);
}
#[test]
fn weapon_and_effect_identity_survive_import() {
    let g = profile("MID2_Hunter_Marksmanship").unwrap().gear().unwrap();
    let bow = g
        .items()
        .find(|x| SLOT_NAMES[x.slot] == "main_hand")
        .unwrap();
    assert_eq!(bow.id, 268207);
    assert!(bow.effects);
    let w = bow.weapon.as_ref().unwrap();
    assert_eq!((w.min + w.max, w.speed), (934., 3.));
    assert_eq!(
        (g.totals()[1], g.ratings().crit, g.ratings().haste),
        (1915, 1232., 349.)
    );
}

#[test]
fn shared_replacement_matches_native_slot_changes() {
    let mut seen = BTreeSet::new();
    let mut specs = BTreeSet::new();
    for row in include_str!("stock_swaps.tsv").lines().skip(2) {
        let mut cols = row.split('\t');
        let name = cols.next().unwrap();
        assert!(seen.insert(name));
        let p = profile(name).unwrap();
        assert_eq!(p.spec, cols.next().unwrap().parse::<u16>().unwrap());
        specs.insert(p.spec);
        let mut choices = retail_formulas::STOCK_ALTERNATIVES
            .iter()
            .filter(|x| x.spec == p.spec && x.id == 249337);
        let neck = choices.next().unwrap();
        assert!(choices.next().is_none());
        let before = p.gear().unwrap();
        let after = before.replaced(neck).unwrap();
        assert_ne!(before.totals(), after.totals());
        assert_eq!(
            after.totals().as_slice(),
            cols.map(|x| x.parse::<i32>().unwrap()).collect::<Vec<_>>(),
            "{name}"
        );
        assert_eq!(
            after.replaced(&p.items[neck.slot]).unwrap().totals(),
            before.totals()
        );
    }
    assert_eq!((seen.len(), specs.len()), (100, 40));
}
