mod support;
use retail_combat::{Event, Ms, Sink};
use std::collections::BTreeMap;

#[derive(Default)]
struct Log(BTreeMap<u32, f64>);
impl Sink for Log {
    fn record(&mut self, _: Ms, e: Event) {
        *self.0.entry(e.spell).or_default() += e.amount;
    }
}

fn totals(malice: bool) -> BTreeMap<u32, f64> {
    let mut entries: Vec<_> = [
        136735, 112198, 112284, 117417, 117383, 117381, 117407, 117385, 117406,
    ]
    .into_iter()
    .map(|id| (id, 1))
    .collect();
    if malice {
        entries.push((117398, 1));
    }
    let (fight, model) = support::control(&[63., 210., 0.], &entries, false);
    let mut log = Log::default();
    for trial in 0..64 {
        fight
            .run(&mut model.start(558021, trial), &mut log)
            .unwrap();
    }
    log.0
}

#[test]
fn fury_malice_only_changes_six_hand_attacks() {
    let a = totals(false);
    let b = totals(true);
    assert!(a.keys().eq(b.keys()));
    let mut affected = BTreeMap::new();
    for row in include_str!("malice.csv").lines().skip(1) {
        let mut cols = row.split(',');
        let name = cols.next().unwrap();
        let base = cols.next().unwrap().parse::<f64>().unwrap();
        let ratio = cols.next().unwrap().parse::<f64>().unwrap() / base;
        let id = match name {
            "crushing_blow_mh" => 335098,
            "crushing_blow_oh" => 335100,
            "raging_blow_mh" => 96103,
            "raging_blow_oh" => 85384,
            "execute_mainhand" => 280849,
            "execute_offhand" => 163558,
            _ => {
                assert!((ratio - 1.).abs() < 1e-10, "{name}");
                continue;
            }
        };
        assert!(a[&id] > 0. && ratio > 1.);
        affected.insert(id, ratio);
    }
    assert_eq!(affected.len(), 6);
    for (id, base) in a {
        let expected = affected.get(&id).copied().unwrap_or(1.);
        assert!((b[&id] / base - expected).abs() < 1e-10, "spell {id}");
    }
}
