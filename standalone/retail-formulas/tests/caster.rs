use retail_formulas::caster::Direct;
use std::collections::BTreeSet;

#[test]
fn native_openers() {
    let mut keys = BTreeSet::new();
    let mut outcomes = BTreeSet::new();
    for row in include_str!("caster.tsv").lines().skip(1) {
        let s: Vec<_> = row.split('\t').collect();
        let n = |i: usize| s[i].parse::<u64>().unwrap();
        let f = |i: usize| s[i].parse::<f64>().unwrap();
        assert!(keys.insert((s[0], n(1), n(2), n(3))));
        let cast = Direct::opening(s[0], n(1) == 1, n(2) as u32).unwrap();
        let a = cast.stats;
        assert_eq!(u64::from(cast.spell), n(4));
        for (i, x) in [
            a.intellect as f64,
            a.power,
            a.cast_speed,
            a.crit,
            a.versatility,
        ]
        .into_iter()
        .enumerate()
        {
            assert!((x - f(i + 5)).abs() < 1e-12, "{row} field {i} got {x}");
        }
        assert_eq!(
            [cast.cast, cast.gcd, cast.cast + cast.flight, cast.cooldown],
            [n(10), n(11), n(12), n(13)],
            "{row}"
        );
        assert_eq!(cast.insanity, f(14));
        assert!(matches!(s[15], "hit" | "crit"));
        outcomes.insert((s[0], n(1), s[15]));
        let d = cast.damage(s[15] == "crit");
        assert!((d - f(16)).abs() < 1e-5, "{row} got {d}");
        assert!(
            (cast.expected() - (cast.hit * (1. - a.crit) + cast.damage(true) * a.crit)).abs()
                < 1e-9
        );
    }
    assert_eq!((keys.len(), outcomes.len()), (272, 16));
}

#[test]
fn rejects_other_builds_and_distances() {
    assert!(Direct::opening("MID2_Hunter_Marksmanship", false, 30).is_err());
    for distance in [0, 41] {
        assert!(Direct::opening("MID2_Mage_Fire", true, distance).is_err());
    }
}
