//! Diagnostic controls, never a market approval. Each input is a bare
//! equipment row in the same format as the level-81 static snapshot.
mod thane_common;
use retail_combat::{trials::Accumulator, Encounter, Event, Kind, Ms, Phase, Sink};
use retail_formulas::fury::thane::Thane;
use std::collections::BTreeMap;
use std::io::{self, BufRead};

#[derive(Default)]
struct Damage {
    total: f64,
    amounts: BTreeMap<u32, f64>,
}
impl Sink for Damage {
    fn record(&mut self, _: Ms, e: Event) {
        assert_eq!(e.kind, Kind::Damage);
        self.total += e.amount;
        *self.amounts.entry(e.spell).or_default() += e.amount;
    }
}

fn main() {
    let mut args = std::env::args().skip(1);
    let text = std::fs::read_to_string(args.next().expect("profile")).unwrap();
    let actor = Thane::from_profile(&text).expect("unsupported profile");
    let seed = args.next().expect("seed").parse().unwrap();
    let n: u64 = args.next().expect("trials").parse().unwrap();
    assert!(args.next().is_none() && n >= 2);
    let control = Encounter::new(vec![Phase {
        duration: 120000,
        enemies: vec![1],
        moving: false,
        in_melee: true,
    }])
    .unwrap();
    for row in io::stdin().lock().lines() {
        let line = row.unwrap();
        let mut fields = line.split_whitespace();
        assert_eq!(fields.next(), Some("full"));
        let battle = actor.battle(thane_common::equipment(fields)).unwrap();
        let mut damage = Damage::default();
        let mut dps = Accumulator::default();
        let mut casts = BTreeMap::<_, u64>::new();
        let mut spent = 0.;
        let mut rage = 0.;
        let mut overflow = 0.;
        for trial in 0..n {
            let mut player = battle.start(seed, trial, true);
            damage.total = 0.;
            control.run(&mut player, &mut damage).unwrap();
            dps.push(damage.total / 120.).unwrap();
            let base = player.fighter();
            spent += base.gained - base.rage;
            rage += base.gained;
            overflow += base.overflow;
            for step in player.trace().unwrap() {
                *casts.entry(step.action).or_default() += 1;
                if trial == 0 {
                    println!("trace {} {} {:.6}", step.ms, step.action, step.rage);
                }
            }
        }
        let total = dps.finish().unwrap();
        let scale = n as f64;
        for (spell, amount) in damage.amounts {
            println!("damage {spell} {:.8}", amount / (scale * 120.));
        }
        for (name, count) in casts {
            println!("casts {name} {:.8}", count as f64 / scale);
        }
        for (name, amount) in [("gained", rage), ("spent", spent), ("overflow", overflow)] {
            println!("rage {name} {:.8}", amount / scale);
        }
        println!("total {} {} {}", total.mean, total.se, total.count);
    }
}
