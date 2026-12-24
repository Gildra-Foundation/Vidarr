use retail_combat::{Encounter, Event, Ms, Phase, Sink};
use retail_formulas::fury::controlled::{rage::BladeCast, CombatStats};

#[derive(Default)]
struct Log(Vec<(Ms, Event)>);
impl Sink for Log {
    fn record(&mut self, now: Ms, event: Event) {
        self.0.push((now, event));
    }
}

fn phase(duration: Ms, targets: Vec<u32>) -> Phase {
    Phase {
        duration,
        enemies: targets,
        moving: false,
        in_melee: true,
    }
}

fn run(phases: Vec<Phase>) -> (Log, f64) {
    // Trace hits are normalized to noncritical damage.
    let mut stats = CombatStats::probe();
    stats.crit = 0.;
    let mut cast = BladeCast::prepare(stats).unwrap();
    let mut log = Log::default();
    Encounter::new(phases)
        .unwrap()
        .run(&mut cast, &mut log)
        .unwrap();
    (log, cast.rage())
}

#[test]
fn live_hand_sweeps() {
    let mut rows = include_str!("blade.csv").lines().skip(1);
    for n in [1, 2, 5, 8, 9, 20, 24] {
        let (log, rage) = run(vec![phase(4500, (1..=n).collect())]);
        let mut events = log.0.into_iter();
        let mut gains = 0.;
        for _ in 0..5 {
            let v: Vec<f64> = rows
                .next()
                .unwrap()
                .split(',')
                .map(|s| s.parse().unwrap())
                .collect();
            assert_eq!(v[0], n as f64);
            gains += v[2];
            for (id, amount) in [(50622, v[3]), (95738, v[4])] {
                for unit in 1..=n {
                    let (at, e) = events.next().unwrap();
                    assert_eq!((at, e.target, e.spell), (v[1] as Ms, unit, id));
                    assert!(
                        (e.amount - amount).abs() < 1e-6,
                        "{at} {id} {} {amount}",
                        e.amount
                    );
                }
            }
        }
        assert_eq!(rage, gains);
        assert!(events.next().is_none());
    }
    assert!(rows.next().is_none());
}

#[test]
fn targets_keep_their_own_stacks_across_phases() {
    let (log, rage) = run(vec![
        phase(993, vec![2]),
        phase(100, vec![3, 2]),
        phase(1500, vec![]),
        phase(1600, vec![2, 3]),
    ]);
    assert_eq!(rage, 20.);
    let hits = |at| {
        log.0
            .iter()
            .filter(|(t, e)| *t == at && e.spell == 50622)
            .map(|(_, e)| e.amount)
            .collect::<Vec<_>>()
    };
    let first = hits(993);
    assert!((first[1] / first[0] - 1.01).abs() < 1e-10);
    assert!(hits(1986).is_empty());
    let last = hits(2979);
    assert!((last[0] / first[0] - 1.02).abs() < 1e-10);
    assert!((last[1] / first[0] - 1.01).abs() < 1e-10);
}

#[test]
fn live_add_waves_reuse_enemy_names_but_start_fresh_stacks() {
    let (log, rage) = run(vec![
        phase(500, vec![1]),
        phase(2000, vec![1, 2, 3]),
        phase(1000, vec![1]),
        phase(1000, vec![1, 4, 5]),
    ]);
    let mut rows = include_str!("blade_waves.csv").lines().skip(1);
    let mut gained = 0.;
    assert_eq!(log.0.len(), 22);
    for (at, hit) in log.0 {
        let v: Vec<f64> = rows
            .next()
            .unwrap()
            .split(',')
            .map(|s| s.parse().unwrap())
            .collect();
        assert_eq!(
            (at, hit.target, hit.spell),
            (v[0] as Ms, v[1] as u32, v[2] as u32)
        );
        assert!((hit.amount - v[3]).abs() < 1e-6);
        gained += v[4];
    }
    assert!(rows.next().is_none());
    assert_eq!(rage, gained);
}
