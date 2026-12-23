use retail_combat::{Encounter, Phase};
use retail_formulas::fury::controlled::Plan;
fn main() {
    let plan = Plan::prepare();
    for seconds in [60, 180, 300] {
        let scenario = Encounter::new(vec![Phase {
            duration: seconds * 1000,
            enemies: vec![1],
            moving: false,
            in_melee: true,
        }])
        .unwrap();
        let mut actor = plan.start();
        let dps = scenario.dps(&mut actor).unwrap();
        println!("{seconds} {} {} {dps:.6}", actor.casts[0], actor.casts[1]);
    }
}
