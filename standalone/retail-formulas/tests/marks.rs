use retail_combat::{Actor, Encounter, Error, Event, Kind, Ms, Output, Phase, Sink, Window};
use retail_formulas::{
    marks::{Marks, Plan},
    ratings::Ratings,
};

#[derive(Default)]
struct Hits(Vec<(Ms, u32, f64)>);
impl Sink for Hits {
    fn record(&mut self, time: Ms, event: Event) {
        assert_eq!(
            (event.source, event.target, event.kind),
            (7, 1, Kind::Damage)
        );
        self.0.push((time, event.spell, event.amount));
    }
}
struct Trace<'a>(Marks<'a>, Vec<(Ms, u32, f64)>);
impl Actor for Trace<'_> {
    fn step<S: Sink>(
        &mut self,
        now: Ms,
        w: &Window<'_>,
        out: &mut Output<'_, S>,
    ) -> Result<Option<Ms>, Error> {
        let before = self.0.spends();
        let next = self.0.step(now, w, out)?;
        if self.0.spends() != before {
            self.1.push((now, 0, self.0.focus()));
        }
        Ok(next)
    }
}
fn phase(duration: Ms) -> Phase {
    Phase {
        duration,
        moving: false,
        in_melee: false,
        enemies: vec![1],
    }
}
#[test]
fn live_missiles_and_focus() {
    let mut cases = std::collections::BTreeMap::new();
    for row in include_str!("marks.csv").lines().skip(1) {
        let mut r = row.split(',');
        let key: [u32; 6] = std::array::from_fn(|_| r.next().unwrap().parse().unwrap());
        let time: Ms = r.next().unwrap().parse().unwrap();
        let spell = match r.next().unwrap() {
            "focus" => 0,
            x => x.parse::<u32>().unwrap(),
        };
        let amount: f64 = r.next().unwrap().parse().unwrap();
        cases
            .entry(key)
            .or_insert_with(Vec::new)
            .push((time, spell, amount));
    }
    assert_eq!(cases.len(), 8);
    for (key, expected) in cases {
        let [_, agi, sum, rating, seconds, yards] = key;
        let plan = Plan::human_bow(
            agi,
            sum,
            Ratings::secondary([rating as f64; 4]),
            yards as f64,
        )
        .unwrap();
        let mut trace = Trace(plan.start(7), vec![]);
        let mut hits = Hits::default();
        let fight = Encounter::new(vec![phase(seconds as Ms * 1000)]).unwrap();
        fight.run(&mut trace, &mut hits).unwrap();
        hits.0.extend(trace.1);
        hits.0.sort_by_key(|x| (x.0, x.1));
        for (a, b) in hits.0.iter().zip(&expected) {
            assert!(
                a.0 == b.0 && a.1 == b.1 && (a.2 - b.2).abs() < 1e-6,
                "{key:?} {a:?} vs {b:?}"
            );
        }
        assert_eq!(hits.0.len(), expected.len());
        let dps = expected
            .iter()
            .filter(|x| x.1 != 0)
            .map(|x| x.2)
            .sum::<f64>()
            / seconds as f64;
        assert!((fight.dps(&mut plan.start(7)).unwrap() - dps).abs() < 1e-6);
    }
}
#[test]
fn reject_unsupported_modes_and_exclude_late_hits() {
    let plan = Plan::human_bow(135, 608, Ratings::default(), 40.).unwrap();
    for mut p in [phase(5000), phase(6000)] {
        if p.duration == 5000 {
            p.moving = true;
        } else {
            p.enemies.push(2);
        }
        assert_eq!(
            Encounter::new(vec![p]).unwrap().dps(&mut plan.start(7)),
            Err(Error::Unsupported)
        );
    }
    let run = |duration| {
        Encounter::new(vec![phase(duration)])
            .unwrap()
            .dps(&mut plan.start(7))
            .unwrap()
    };
    assert_eq!(run(571), 0.);
    assert!(run(572) > 0.);
}
