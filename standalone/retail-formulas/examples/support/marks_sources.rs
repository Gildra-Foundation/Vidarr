use retail_combat::{Event, Ms, Sink};
#[derive(Default)]
pub struct Sources(pub [f64; 14]);
impl Sink for Sources {
    fn record(&mut self, _: Ms, e: Event) {
        let index = match e.spell {
            75 => 0,
            185358 => 1,
            56641 => 2,
            19434 => 3,
            257045 => 4,
            212431 => 5,
            53351 => 6,
            260247 => 7,
            269576 => 8,
            1253733 => 9,
            1253836 => 10,
            1266081 => 11,
            1286970 => 12,
            1287663 => 13,
            _ => panic!("unexpected source {}", e.spell),
        };
        self.0[index] += e.amount;
    }
}
