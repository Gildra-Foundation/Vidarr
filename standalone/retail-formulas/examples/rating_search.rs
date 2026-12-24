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
        let stats = CombatStats::probe()
            .human_ratings(raw.map(f64::from))
            .map_err(|_| "invalid ratings")?;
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
