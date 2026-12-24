mod support;
use retail_combat::{Event, Ms, Sink};

#[derive(Default)]
struct Log {
    total: f64,
    baths: usize,
    parts: [f64; 5],
}
impl Sink for Log {
    fn record(&mut self, _: Ms, e: Event) {
        self.total += e.amount;
        self.baths += usize::from(e.spell == 335096);
        let i = match e.spell {
            23881 | 335096 => 0,
            113344 => 1,
            96103 | 85384 | 335098 | 335100 => 2,
            50622 | 95738 => 3,
            445579 => 4,
            _ => return,
        };
        self.parts[i] += e.amount;
    }
}
#[test]
fn native_slayer_procs() {
    let mut failures = Vec::new();
    let mut cases = 0;
    for line in include_str!("unhinged.csv").lines().skip(1) {
        let row: Vec<f64> = line.split(',').map(|s| s.parse().unwrap()).collect();
        let mask = row[52] as u8;
        let mut extra: Vec<_> = [
            136735, 112198, 112284, 117417, 117383, 117381, 117407, 117385, 117406,
        ]
        .into_iter()
        .map(|id| (id, 1))
        .collect();
        for (i, key) in [136074, 123770, 117398].into_iter().enumerate() {
            if mask & (1 << i) != 0 {
                extra.push((key, 1));
            }
        }
        let (fight, model) = support::control(&row, &extra, true);
        let mut log = Log::default();
        let mut totals = [0.; 6];
        let trials = 10000;
        for i in 0..trials {
            let mut actor = model.start(1491007, i);
            fight.run(&mut actor, &mut log).unwrap();
            let sums = [
                actor.unhinged[0] as f64,
                actor.unhinged[1] as f64,
                actor.opportunist_ms() as f64 / (row[1] * 10.),
                actor.rotation.enrage_ms / (row[1] * 10.),
                actor.gained,
                actor.rotation.casts[0] as f64,
            ];
            for (sum, v) in totals.iter_mut().zip(sums) {
                *sum += v;
            }
            assert!(
                (actor.gained - actor.rage - 80. * actor.rampages as f64 - actor.execute.spent)
                    .abs()
                    < 1e-7
            );
        }
        let n = trials as f64;
        let refs = [row[46], row[48], row[49], row[6], row[7], row[50] + row[51]];
        let deltas: [f64; 6] = std::array::from_fn(|i| totals[i] / n - refs[i]);
        let base = [
            row[11] + row[45] + row[47],
            row[13],
            row[12],
            row[30] + row[31],
            row[36],
        ];
        let parts: [f64; 5] =
            std::array::from_fn(|i| 100. * (log.parts[i] / n / row[1] / base[i] - 1.));
        let dps = log.total / n / row[1];
        let error = 100. * (dps / row[4] - 1.);
        println!(
            "{mask} {}s +{} DPS {dps:.3} {error:+.4}% parts {parts:.3?} deltas {deltas:.4?}",
            row[1], row[2]
        );
        // A rare Bloodbath contributes less than one cast per fight in
        // controls without Unhinged. Separate frequency from damage per cast.
        let baths = log.baths as f64 / n;
        let expected = row[51] + row[48];
        let per_cast = 100. * (log.parts[1] / n / row[1] / base[1] * expected / baths - 1.);
        println!(
            "Bloodbath count {baths:.5} expected {expected:.5} bleed per cast {per_cast:+.4}%"
        );
        if error.abs() > 0.5
            || parts
                .iter()
                .enumerate()
                .any(|(i, e)| (i != 1 || expected >= 1.) && e.abs() > 1.)
            || !per_cast.is_finite()
            || per_cast.abs() > 1.
            || (baths - expected).abs() > 0.03
            || deltas
                .into_iter()
                .zip([0.06, 0.06, 0.5, 0.5, 10., 0.15])
                .any(|(x, t)| x.abs() > t)
        {
            failures.push((mask, row[1], row[2]));
        }
        cases += 1;
    }
    assert_eq!(cases, 10);
    assert!(failures.is_empty(), "{failures:?}");
}

#[test]
fn opportunist_only_modifies_blow_damage_on_paired_paths() {
    let mut entries: Vec<_> = [
        136735, 112198, 112284, 117417, 117383, 117381, 117407, 117385, 117406,
    ]
    .into_iter()
    .map(|id| (id, 1))
    .collect();
    let row = [63., 210., 550.];
    let (fight, base) = support::control(&row, &entries, true);
    entries.push((123770, 1));
    let (_, enabled) = support::control(&row, &entries, true);
    let mut changed = 0;
    for i in 0..128 {
        let mut a = base.start(1491007, i);
        let mut b = enabled.start(1491007, i);
        let (mut original, mut buffed) = (Log::default(), Log::default());
        fight.run(&mut a, &mut original).unwrap();
        fight.run(&mut b, &mut buffed).unwrap();
        assert_eq!(a.rotation.casts, b.rotation.casts);
        assert_eq!(
            (a.rage, a.gained, a.rampages),
            (b.rage, b.gained, b.rampages)
        );
        assert_eq!(original.baths, buffed.baths);
        let delta = buffed.parts[2] - original.parts[2];
        assert!(delta >= 0.);
        changed += usize::from(delta > 0.);
        assert!((buffed.total - original.total - delta).abs() < 1e-7);
        buffed.parts[2] = original.parts[2];
        assert_eq!(buffed.parts, original.parts);
    }
    assert!(changed > 0);
}
