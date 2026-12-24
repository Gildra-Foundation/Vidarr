use retail_combat::{Encounter, Event, Ms, Phase, Sink};
use retail_formulas::fury::controlled::{rage::WhirlwindCast, CombatStats};

#[derive(Default)]
struct Log(Vec<(Ms, Event)>);
impl Sink for Log {
    fn record(&mut self, time: Ms, event: Event) {
        self.0.push((time, event));
    }
}

fn phase(duration: Ms, enemies: Vec<u32>) -> Phase {
    Phase {
        duration,
        enemies,
        moving: false,
        in_melee: true,
    }
}

fn run(name: &str, phases: Vec<Phase>) -> (Log, f64) {
    let mut stats = CombatStats::probe();
    stats.crit = 0.;
    let ranks: &[(u32, u8)] = match name {
        "base" => &[],
        "improved" => &[(112298, 1)],
        "meat_cleaver" => &[(112298, 1), (136452, 1)],
        "carving_blades" => &[(112298, 1), (137487, 1)],
        _ => panic!(),
    };
    let mut cast = WhirlwindCast::prepare(stats, ranks).unwrap();
    let mut log = Log::default();
    Encounter::new(phases)
        .unwrap()
        .run(&mut cast, &mut log)
        .unwrap();
    (log, cast.rage())
}

#[test]
fn live_whirlwind_children() {
    let mut lines = include_str!("whirlwind_aoe.csv").lines().skip(1);
    for talent in ["base", "improved", "meat_cleaver", "carving_blades"] {
        for n in [1, 2, 3, 5, 6, 20, 24] {
            let (log, rage) = run(talent, vec![phase(1000, (1..=n).collect())]);
            let mut events = log.0.into_iter();
            for _ in 0..6 {
                let row = lines.next().unwrap();
                let fields: Vec<_> = row.split(',').collect();
                assert_eq!(fields[0], talent);
                assert_eq!(fields[1].parse::<u32>().unwrap(), n);
                assert_eq!(fields[2].parse::<f64>().unwrap(), rage);
                for unit in 1..=n {
                    let (at, e) = events.next().unwrap();
                    assert_eq!(
                        (at, e.target, e.spell),
                        (fields[3].parse().unwrap(), unit, fields[4].parse().unwrap())
                    );
                    assert!(
                        (e.amount - fields[5].parse::<f64>().unwrap()).abs() < 1.1e-6,
                        "{row} got {}",
                        e.amount
                    );
                }
            }
            assert!(events.next().is_none());
        }
    }
    assert!(lines.next().is_none());
}

#[test]
fn live_adds_arrive_and_leave_between_hits() {
    let (log, rage) = run(
        "meat_cleaver",
        vec![
            phase(100, vec![1]),
            phase(200, vec![1, 2, 3]),
            phase(700, vec![1]),
        ],
    );
    let mut events = log.0.into_iter();
    let mut rows = 0;
    for row in include_str!("whirlwind_waves.csv").lines().skip(1) {
        rows += 1;
        let f: Vec<_> = row.split(',').collect();
        assert_eq!(rage, f[2].parse::<f64>().unwrap());
        for unit in 1..=f[1].parse::<u32>().unwrap() {
            let (time, e) = events.next().unwrap();
            assert_eq!(
                (time, e.target, e.spell),
                (f[3].parse().unwrap(), unit, f[4].parse().unwrap())
            );
            assert!((e.amount - f[5].parse::<f64>().unwrap()).abs() < 1.1e-6);
        }
    }
    assert_eq!(rows, 6);
    assert!(events.next().is_none());
}
