use retail_combat::{batch, Encounter, Phase};
use retail_formulas::fury::controlled::{CombatStats, Plan};
use std::io::{self, BufRead};

fn main() {
    let workers = std::env::args().nth(1).unwrap().parse().unwrap();
    let encounter = Encounter::new(vec![Phase {
        duration: 210000,
        enemies: vec![1],
        moving: false,
        in_melee: true,
    }])
    .unwrap();
    let inputs: Vec<[u16; 4]> = io::stdin()
        .lock()
        .lines()
        .map(|line| {
            line.unwrap()
                .split_whitespace()
                .map(|s| s.parse().unwrap())
                .collect::<Vec<_>>()
                .try_into()
                .unwrap()
        })
        .collect();
    let scores = batch::evaluate(&inputs, workers, |&raw| {
        if raw.iter().any(|&v| v > 600) {
            return Err("probe supports low ratings only");
        }
        let [c, h, m, v] = raw.map(|x| (f64::from(x) * 1.02).round());
        let stats = CombatStats {
            crit: 0.05 + c / 4600.,
            haste: h / 4400.,
            mastery_points: 8. + m / 46.,
            versatility: v / 5400.,
            ..CombatStats::probe()
        };
        let plan = Plan::reckless_abandon(stats).map_err(|_| "invalid build")?;
        encounter
            .dps(&mut plan.start())
            .map_err(|_| "unsupported encounter")
    })
    .unwrap();
    for score in scores {
        println!("{score:.9}");
    }
}
