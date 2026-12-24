use retail_combat::{Encounter, Event, Ms, Phase, Sink};
use retail_formulas::fury::controlled::{
    rage::{PlateSlots, SlayerTalents, Weapon},
    ProbeRace,
};

#[derive(Default)]
struct Log {
    total: f64,
    rampage: f64,
    odyn: f64,
    casts: u32,
    ticks: u32,
}
impl Sink for Log {
    fn record(&mut self, _: Ms, e: Event) {
        self.total += e.amount;
        match e.spell {
            184707 | 184709 | 201363 | 201364 => self.rampage += e.amount,
            385060..=385062 => {
                self.odyn += e.amount;
                if e.spell == 385062 {
                    self.casts += 1;
                }
                if e.spell == 385060 {
                    self.ticks += 1;
                }
            }
            _ => (),
        }
    }
}

const MID1: &str = include_str!("../../fury-poc/inputs/MID1.simc");

#[test]
fn plate() {
    let tree = SlayerTalents::from_profile(MID1).unwrap();
    let race = ProbeRace::from_profile(MID1).unwrap();
    let rows: Vec<_> = include_str!("plate.csv").lines().skip(1).collect();
    assert_eq!(rows.len(), 12);
    let mut max = 0_f64;
    let mut gains = 0.;
    for pair in rows.chunks_exact(2) {
        let mut base = None;
        for line in pair {
            let v: Vec<f64> = line.split(',').map(|s| s.parse().unwrap()).collect();
            let mut strength = 124. + 136.;
            let mut ratings = [81., 137., 184., 0.];
            let mut armor = 0.;
            let mut ids = [0; 8];
            let mut enabled = 0;
            for (i, row) in include_str!("equipped_items.csv")
                .lines()
                .skip(1)
                .take(8 + 2 * v[2] as usize)
                .enumerate()
            {
                let cols: Vec<_> = row.splitn(15, ',').collect();
                assert_eq!(cols[0], "MID1");
                let stat = |k: usize| cols[k].parse::<f64>().unwrap();
                if i < 8 {
                    assert_eq!(cols[4], "1");
                    ids[i] = stat(2) as u32;
                    if cols[5] == "1990" {
                        // Suppress a threshold without changing the item stats.
                        if enabled >= v[0] as usize {
                            ids[i] = 1 + i as u32;
                        }
                        enabled += 1;
                    }
                }
                strength += stat(7);
                for j in 0..4 {
                    ratings[j] += stat(8 + j);
                }
                armor += stat(12) + stat(13);
            }
            assert_eq!(ratings, v[3..7]);
            let mut dps = [93.32467651367188, 102.43816375732422];
            let mut weapons = [335.5, 368.5].map(|average| Weapon {
                speed_ms: 3600,
                average,
            });
            if v[1] == 1. {
                dps.reverse();
                weapons.reverse();
            }
            let (stats, ap) = race.stats(strength, ratings, dps).unwrap();
            let plan = tree
                .prepare_with_plate(stats, ap, weapons, armor, PlateSlots(ids))
                .unwrap();
            let fight = Encounter::new(vec![Phase {
                duration: (v[9] * 1000.) as u64,
                enemies: vec![1],
                moving: false,
                in_melee: true,
            }])
            .unwrap();
            let mut log = Log::default();
            let mut sums = [0.; 3];
            let n = 10000;
            for i in 0..n {
                let mut a = plan.start(7700571, i);
                fight.run(&mut a, &mut log).unwrap();
                sums[0] += a.gained;
                sums[1] += a.rampages as f64;
                sums[2] += a.berserk_ms as f64 / (10. * v[9]);
            }
            let [rage, ramp, berserk] = sums.map(|x| x / n as f64);
            let sec = n as f64 * v[9];
            let dps = log.total / sec;
            let err = 100. * (dps / v[11] - 1.);
            let casts = log.casts as f64 / n as f64;
            let ticks = (log.ticks - log.casts) as f64 / n as f64;
            let odyn = v[18] + v[19] + v[20];
            println!("{} {} {} dps {dps:.3} err {err:.5} rage {:.3} ramp {:.3} dmg {:.3} casts {:.4} ticks {:.4} odyn {:.3} berserk {:.3}",v[0],v[1],v[2],rage-v[13],ramp-v[14],log.rampage/sec-v[15],casts-v[16],ticks-v[17],log.odyn/sec-odyn,berserk-v[21]);
            assert!(
                err.is_finite()
                    && (rage - v[13]).abs() < 5.
                    && (ramp - v[14]).abs() < 0.15
                    && (berserk - v[21]).abs() < 0.15
            );
            assert!(
                (log.rampage / sec / v[15] - 1.).abs() < 0.01
                    && (log.odyn / sec / odyn - 1.).abs() < 0.015
            );
            assert!((casts - v[16]).abs() < 0.03 && (ticks - v[17]).abs() < 0.1);
            max = max.max(err.abs());
            if let Some((model, sim)) = base {
                let delta: f64 = 100. * (dps / model - v[11] / sim);
                assert_eq!(dps > model, v[11] > sim);
                println!("gain {delta:.5}");
                gains += delta.abs();
            } else {
                base = Some((dps, v[11]));
            }
        }
    }
    println!("max {max:.6}, gain {:.6}", gains / 6.);
    assert!(max <= 0.5 && gains / 6. <= 0.2);
}
