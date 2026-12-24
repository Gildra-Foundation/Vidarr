use retail_combat::{Encounter, Phase};
use retail_formulas::{
    fury::controlled::{
        rage::{SlayerTalents, Weapon},
        CombatStats,
    },
    loadout::from_profile,
};

const MID2: &str = include_str!("../../fury-poc/inputs/MID2.simc");

fn specialization(profile: &str) -> Vec<(u32, u8)> {
    let mut nodes: Vec<_> = from_profile(72, profile)
        .unwrap()
        .active
        .iter()
        .filter(|t| matches!(t.talent().tree, 2..=4))
        .map(|t| (t.talent().entry, t.rank()))
        .collect();
    nodes.sort();
    nodes
}

#[test]
fn incomplete_real_builds_fail_closed() {
    assert_eq!(
        specialization(MID2),
        specialization(include_str!("../../fury-poc/inputs/MID1.simc"))
    );
    let mid1 = include_str!("../../fury-poc/inputs/MID1.simc");
    SlayerTalents::from_profile(mid1).unwrap();
    for text in [MID2, include_str!("../../fury-poc/hero.simc")] {
        let parsed = from_profile(72, text).unwrap();
        let coverage = SlayerTalents::coverage(&parsed);
        assert!(SlayerTalents::from_profile(text).is_err());
        assert!(!coverage.unsupported.is_empty());
        println!("{} {coverage:?}", text.lines().next().unwrap());
        if text == MID2 {
            assert!(coverage.missing.is_empty());
            assert_eq!(coverage.unsupported.len(), 5);
            for id in coverage.unsupported {
                assert!(matches!(retail_formulas::talent(id).unwrap().tree, 6));
            }
        }
    }
}

#[test]
fn imported_slayer() {
    let rows: Vec<_> = include_str!("imported.csv").lines().skip(1).collect();
    assert_eq!(rows.len(), 16);
    let mut total_gain = 0.;
    let mut matched = 0;
    for pair in rows.chunks_exact(2) {
        let mut baseline = None;
        for line in pair {
            let (fields, code) = line.rsplit_once(',').unwrap();
            let v: Vec<f64> = fields.split(',').map(|s| s.parse().unwrap()).collect();
            let profile = format!("talents={code}");
            let nodes = specialization(&profile);
            for (i, key) in [112266, 112299, 112292].into_iter().enumerate() {
                assert_eq!(
                    nodes.iter().find(|t| t.0 == key).map_or(0, |t| t.1),
                    v[i] as u8
                );
            }
            if v[3] >= 1. {
                assert_eq!(nodes, specialization(MID2));
                matched += 1;
            }
            let talents = SlayerTalents::from_profile(&profile).unwrap();
            let mut stats = CombatStats::probe();
            if v[5] > 0. {
                stats = stats.human_ratings([v[5]; 4]).unwrap();
            }
            let plan = talents
                .prepare(
                    stats,
                    868.,
                    [Weapon {
                        speed_ms: 3600,
                        average: 335.5,
                    }; 2],
                )
                .unwrap();
            let fight = Encounter::new(vec![Phase {
                duration: (v[4] * 1000.) as u64,
                enemies: vec![1],
                moving: false,
                in_melee: true,
            }])
            .unwrap();
            let mut sums = [0.; 5];
            let n = 10000;
            for i in 0..n {
                let mut a = plan.start(5270031, i);
                let dps = fight.dps(&mut a).unwrap();
                for (s, x) in sums.iter_mut().zip([
                    dps,
                    a.rotation.enrage_ms / (10. * v[4]),
                    a.gained,
                    a.executioner_ms() as f64 / (10. * v[4]),
                    a.rotation.reck_ms as f64 / (10. * v[4]),
                ]) {
                    *s += x;
                }
            }
            let [dps, enrage, rage, executioner, reck] = sums.map(|x| x / n as f64);
            let error = 100. * (dps / v[7] - 1.);
            println!(
                "{:?} +{} DPS {error:.5}% Enrage {:.4} rage {:.4} Executioner {:.4} Recklessness {:.4}",
                &v[..4],
                v[5],
                enrage - v[9],
                rage - v[10],
                executioner - v[11],
                reck - v[12]
            );
            if let Some((tree, model, sim)) = baseline {
                assert_eq!((code, 550.), (tree, v[5]));
                let diff: f64 = 100. * (dps / model - v[7] / sim);
                println!("gain {diff:.6}");
                total_gain += diff.abs();
            } else {
                assert_eq!(v[5], 0.);
                baseline = Some((code, dps, v[7]));
            }
            assert!(
                error.abs() <= 0.5
                    && (enrage - v[9]).abs() < 0.5
                    && (rage - v[10]).abs() < 5.
                    && (executioner - v[11]).abs() < 1.
                    && (reck - v[12]).abs() < 0.5
            );
        }
    }
    assert_eq!(matched, 8);
    println!("mean gain error {:.6}", total_gain / 8.);
    assert!(total_gain / 8. <= 0.2);
}
