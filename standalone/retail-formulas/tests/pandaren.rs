use retail_combat::{Encounter, Phase};
use retail_formulas::fury::controlled::{
    rage::{SlayerTalents, Weapon},
    ProbeRace,
};

const MID1: &str = include_str!("../../fury-poc/inputs/MID1.simc");
#[test]
fn profile_stats_reject_unsupported_races_levels_and_duplicates() {
    for text in [
        MID1.replace("level=90", "level=81"),
        MID1.replace("race=pandaren", "race=dwarf"),
        MID1.replace("spec=fury", "spec=arms"),
        format!("{MID1}\nrace=human"),
    ] {
        assert!(ProbeRace::from_profile(&text).is_err());
    }
}

#[test]
fn mid1_race_and_tree() {
    let race = ProbeRace::from_profile(MID1).unwrap();
    assert_eq!(race, ProbeRace::Pandaren);
    let tree = SlayerTalents::from_profile(MID1).unwrap();
    let mut baseline = None;
    let mut count = 0;
    for line in include_str!("pandaren.csv").lines().skip(1) {
        let v: Vec<f64> = line
            .strip_prefix("pandaren,")
            .unwrap()
            .split(',')
            .map(|s| s.parse().unwrap())
            .collect();
        let ratings = if v[1] == 0. {
            [130., 32., 0., 0.]
        } else {
            [v[1]; 4]
        };
        let (stats, ap) = race.stats(248., ratings, [93.32467651367188; 2]).unwrap();
        assert_eq!((stats.main_ap, stats.off_ap, ap), (1427., 1427., 868.));
        assert_eq!(v[8], 989.);
        assert_eq!([v[9], v[10]], ratings[..2]);
        let plan = tree
            .prepare_with_armor(
                stats,
                ap,
                [Weapon {
                    speed_ms: 3600,
                    average: 335.5,
                }; 2],
                1001.,
            )
            .unwrap();
        let fight = Encounter::new(vec![Phase {
            duration: (v[0] * 1000.) as u64,
            enemies: vec![1],
            moving: false,
            in_melee: true,
        }])
        .unwrap();
        let mut sums = [0.; 4];
        let n = 10000;
        for i in 0..n {
            let mut a = plan.start(6350057, i);
            let dps = fight.dps(&mut a).unwrap();
            for (sum, val) in sums.iter_mut().zip([
                dps,
                a.gained,
                a.wild_ms as f64 / (v[0] * 10.),
                a.white_swings as f64,
            ]) {
                *sum += val;
            }
        }
        let [dps, rage, wild, swings] = sums.map(|x| x / n as f64);
        let error = 100. * (dps / v[3] - 1.);
        println!(
            "rating {} DPS {dps:.4} error {error:.6}% rage {:.3} wild {:.3} swings {:.3}",
            v[1],
            rage - v[5],
            wild - v[6],
            swings - v[7]
        );
        assert!(
            error.abs() <= 0.5
                && (rage - v[5]).abs() < 5.
                && (wild - v[6]).abs() < 1.
                && (swings - v[7]).abs() < 0.5
        );
        if let Some((model, sim)) = baseline {
            let gain: f64 = 100. * (dps / model - v[3] / sim);
            println!("gain {gain:.6}");
            assert!(gain.abs() <= 0.2);
        } else {
            baseline = Some((dps, v[3]));
        }
        count += 1;
    }
    assert_eq!(count, 2);
}
