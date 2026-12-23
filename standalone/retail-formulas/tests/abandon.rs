use retail_combat::{Encounter, Event, Ms, Phase, Sink};
use retail_formulas::fury::{
    controlled::{CombatStats, Plan},
    StrikePlan,
};

#[derive(Default)]
struct Breakdown {
    amount: [f64; 7],
    count: [usize; 7],
}
impl Sink for Breakdown {
    fn record(&mut self, _: Ms, e: Event) {
        let i = if e.spell == 113344 {
            6
        } else {
            StrikePlan::IDS
                .iter()
                .position(|&id| id == e.spell)
                .unwrap()
        };
        self.count[i] += 1;
        self.amount[i] += e.amount;
    }
}

#[test]
fn compare_sources_and_deltas() {
    let mut base = None;
    let mut deltas = vec![];
    let mut failures = vec![];
    for line in include_str!("abandon.csv").lines().skip(1) {
        let fields: Vec<_> = line.split(',').collect();
        let value = |i: usize| fields[i].parse::<f64>().unwrap();
        let seconds = value(0);
        let ms = (seconds * 1000.) as u64;
        let mut stats = CombatStats::probe();
        if fields[1] != "base" {
            // Human Spirit, all four ratings below diminishing returns.
            let rating = value(1) * 1.02;
            stats.crit = 0.05 + rating / 4600.;
            stats.haste = rating / 4400.;
            stats.mastery_points = 8. + rating / 46.;
            stats.versatility = rating / 5400.;
        }
        let plan = Plan::reckless_abandon(stats).unwrap();
        let mut actor = plan.start();
        let encounter = Encounter::new(vec![Phase {
            duration: ms,
            enemies: vec![1],
            moving: false,
            in_melee: true,
        }])
        .unwrap();
        let mut totals = Breakdown::default();
        encounter.run(&mut actor, &mut totals).unwrap();
        let dps = totals.amount.iter().sum::<f64>() / seconds;
        let error = (dps / value(4) - 1.) * 100.;
        let enrage = actor.enrage_ms / seconds / 10.;
        let reck = actor.reck_ms as f64 / seconds / 10.;
        let mut delta = 0.;
        if seconds == 180. {
            if fields[1] == "base" {
                base = Some((dps, value(4)));
            } else {
                let (r, s) = base.unwrap();
                delta = (dps / r - value(4) / s) * 100.;
                deltas.push(delta.abs());
            }
        }
        println!("{seconds} {} {dps:.3} {error:+.4}% enrage={enrage:.3}/{:.3} reck={reck:.3}/{:.3} delta={delta:+.4}",fields[1],value(6),value(7));
        for i in 0..7 {
            let j = 8 + 3 * i;
            let pct = 100. * (totals.amount[i] / seconds / value(j) - 1.);
            let crit_pp = 100. * (actor.expected_crits[i] - value(j + 2)) / value(j + 1);
            if totals.count[i] as f64 != value(j + 1) || pct.abs() > 1. || crit_pp.abs() > 1. {
                failures.push(format!(
                    "{} {} source {i}: {:?}/{}, {pct:.3}% crit={crit_pp:.3}",
                    seconds,
                    fields[1],
                    totals.count[i],
                    value(j + 1)
                ));
            }
        }
        if error.abs() > 0.5 || (enrage - value(6)).abs() > 0.5 || (reck - value(7)).abs() > 0.01 {
            failures.push(format!("failed {seconds} {}", fields[1]));
        }
    }
    assert_eq!(deltas.len(), 4);
    let mae = deltas.iter().sum::<f64>() / 4.;
    println!("MAE={mae:.5}");
    assert!(failures.is_empty(), "{failures:#?}");
    assert!(mae <= 0.2);
}
