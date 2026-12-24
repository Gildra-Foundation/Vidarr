use retail_combat::{Encounter, Event, Ms, Phase, Sink};
use retail_formulas::fury::controlled::{
    rage::{RagePlan, Weapon},
    CombatStats,
};

#[derive(Default)]
struct Log([f64; 12], Option<Ms>, [usize; 4]);
impl Log {
    fn check_target(&self, now: Ms, target: u32) {
        if let Some(first) = self.1.filter(|_| target != 1) {
            let start = first + 30000 * u64::from((target - 2) / 32);
            assert!((start..start + 15000).contains(&now));
        }
    }
}
impl Sink for Log {
    fn record(&mut self, now: Ms, e: Event) {
        self.check_target(now, e.target);
        let idx = match e.spell {
            0 => 0,
            23881 | 335096 => 1,
            96103 | 85384 | 335098 | 335100 => 2,
            184707 | 184709 | 201364 | 201363 => 3,
            113344 => 4,
            199667 | 44949 | 199852 | 199851 => 5,
            388539 => 6,
            280849 => 7,
            163558 => 8,
            262115 => 9,
            445579 => {
                assert_eq!(e.target, 1);
                self.2[2] += 1;
                10
            }
            446005 => {
                if e.target == 1 {
                    self.2[3] += 1;
                }
                11
            }
            _ => panic!(),
        };
        if idx == 0 {
            assert_eq!(e.target, 1);
        }
        if matches!(idx, 7 | 8) {
            self.2[idx - 7] += 1;
        }
        if idx < 5 || (7..=9).contains(&idx) {
            assert!(e.target == 1 || (e.target - 2) % 32 < 4);
        }
        self.0[idx] += e.amount;
    }
}

fn plan(t: u32) -> RagePlan {
    let entries: &[(u32, u8)] = match t {
        0 => &[],
        1 => &[(112298, 1)],
        2 => &[(112298, 1), (136452, 1)],
        4 => &[(112298, 1), (137472, 1)],
        3 => &[(112298, 1), (137487, 1)],
        _ => panic!(),
    };
    RagePlan::cleave_control(
        CombatStats::probe(),
        868.,
        [Weapon {
            speed_ms: 3600,
            average: 335.5,
        }; 2],
        entries,
    )
    .unwrap()
}

fn phase(n: u32, duration: Ms) -> Phase {
    Phase {
        duration,
        enemies: (1..=n).collect(),
        moving: false,
        in_melee: true,
    }
}

#[test]
fn live_slayer_aoe() {
    check(include_str!("cleave.csv"), false);
}

#[test]
fn live_slayer_waves() {
    check(include_str!("cleave_waves.csv"), true);
}

fn check(data: &str, waves: bool) {
    let mut max = 0_f64;
    let mut part = 0_f64;
    let mut rows = 0;
    for line in data.lines().skip(1) {
        let mut v: Vec<f64> = line.split(',').map(|x| x.parse().unwrap()).collect();
        assert_eq!(v.len(), 16);
        let rend = v.remove(2);
        let targets = v[0] as u32;
        let talent = v[1] as u32;
        assert_eq!(rend > 0., talent == 4);
        assert_eq!(
            (targets, talent),
            ([2, 3, 5, 6, 9, 24][rows % 6], (rows / 6) as u32)
        );
        assert_eq!(
            v[2],
            (if waves { 43793090 } else { 41793090 } + rows) as f64
        );
        rows += 1;
        let p = plan(talent);
        let fight = encounter(targets, waves);
        let mut log = Log([0.; 12], waves.then_some(10000), [0; 4]);
        let mut casts = [0.; 4];
        let trials = 5000;
        for i in 0..trials {
            let mut a = p.start(if waves { 44000000 } else { 42000000 }, i);
            fight.run(&mut a, &mut log).unwrap();
            casts[0] += a.spins as f64;
            casts[1] += a.rampages as f64;
            casts[2] += a.gained;
            casts[3] += a.rotation.enrage_ms / 900.;
        }
        let dps = log.0.iter().sum::<f64>() / (trials as f64 * 90.);
        let e = 100. * (dps / v[3] - 1.);
        let parts = std::array::from_fn::<_, 7, _>(|i| {
            let reference = if i == 6 { rend } else { v[5 + i] };
            if reference == 0. {
                assert_eq!(log.0[i], 0.);
                return 0.;
            }
            100. * (log.0[i] / (trials as f64 * 90. * reference) - 1.)
        });
        let timing = std::array::from_fn::<_, 4, _>(|i| casts[i] / trials as f64 - v[11 + i]);
        println!("{targets} {talent} {dps:.3} {e:.4} {parts:.2?} {timing:.3?}");
        assert!(e.is_finite());
        max = max.max(e.abs());
        for x in parts {
            assert!(x.is_finite());
            part = part.max(x.abs());
        }
    }
    println!("max {max} parts {part}");
    assert_eq!(rows, 30);
    assert!(max <= 0.5 && part < 2.);
}

fn encounter(targets: u32, waves: bool) -> Encounter {
    schedule(targets, waves.then_some(10000))
}

fn schedule(targets: u32, first: Option<Ms>) -> Encounter {
    let phases = if let Some(start) = first {
        let mut phases = vec![phase(1, start)];
        for wave in 0..3 {
            let mut pack = phase(targets, 15000);
            for id in &mut pack.enemies[1..] {
                *id += wave * 32;
            }
            phases.push(pack);
            phases.push(phase(1, if wave == 2 { 15000 - start } else { 15000 }));
        }
        phases
    } else {
        vec![phase(targets, 90000)]
    };
    let fight = Encounter::new(phases).unwrap();
    assert_eq!(fight.duration(), 90000);
    fight
}

#[test]
fn live_execute_groups_and_waves() {
    let mut max = [0_f64; 5];
    let mut count = 0;
    for (i, line) in include_str!("cleave_execute.csv")
        .lines()
        .skip(1)
        .enumerate()
    {
        let v: Vec<f64> = line.split(',').map(|x| x.parse().unwrap()).collect();
        assert_eq!(v.len(), 16);
        let waves = i >= 16;
        let t = i / 4 % 4;
        let n = [2, 5, 6, 12][i % 4];
        assert_eq!(
            v[..4],
            [f64::from(waves), t as f64, n as f64, (45793090 + i) as f64]
        );
        let mut ranks = Vec::new();
        if t >= 1 {
            ranks.extend([(112298, 1), (112300, 1), (112279, 1)]);
        }
        if t >= 2 {
            ranks.extend([(112301, 1), (136451, 1)]);
        }
        if t == 2 {
            ranks.push((136452, 1));
        }
        if t == 3 {
            ranks.push((137472, 1));
        }
        let p = RagePlan::cleave_execute_control(
            CombatStats::probe(),
            868.,
            [Weapon {
                speed_ms: 3600,
                average: 335.5,
            }; 2],
            &ranks,
        )
        .unwrap();
        let fight = encounter(n, waves);
        let mut log = Log([0.; 12], waves.then_some(10000), [0; 4]);
        let mut stats = [0.; 6];
        let trials = 5000;
        for j in 0..trials {
            let mut a = p.start(46000000 + i as u64, j);
            fight.run(&mut a, &mut log).unwrap();
            assert!((a.gained - a.rage - 80. * a.rampages as f64 - a.execute.spent).abs() < 1e-7);
            for (sum, value) in stats.iter_mut().zip([
                a.execute.casts as f64,
                a.execute.spent,
                a.execute.procs as f64,
                a.gained,
                a.rampages as f64,
                a.spins as f64,
            ]) {
                *sum += value;
            }
        }
        assert_eq!(log.2[0], log.2[1]);
        assert!(log.2[0] as f64 >= stats[0]);
        if t == 0 {
            assert_eq!(log.2[0] as f64, stats[0]);
        }
        let mut errors = [0.; 5];
        for (k, (sum, reference)) in [log.0.iter().sum(), log.0[7], log.0[8], log.0[9], log.0[6]]
            .into_iter()
            .zip([v[4], v[6], v[7], v[8], v[9]])
            .enumerate()
        {
            if reference == 0. {
                assert_eq!(sum, 0.);
                continue;
            }
            errors[k] = 100. * (sum / (90. * trials as f64 * reference) - 1.);
            assert!(errors[k].is_finite());
            max[k] = max[k].max(errors[k].abs());
        }
        for (k, sum) in stats.iter_mut().enumerate() {
            *sum = *sum / trials as f64 - v[10 + k];
        }
        println!("case {i} {errors:.4?} {stats:.4?}");
        count += 1;
    }
    println!("execute maxima {max:?}");
    assert_eq!(count, 32);
    assert!(max[0] <= 0.5 && max[1..].iter().all(|&x| x < 2.));
}

#[test]
fn live_hero_groups_and_waves() {
    check_hero(include_str!("cleave_hero.csv"), false);
}

#[test]
fn repeat_largest_hero_errors() {
    check_hero(include_str!("cleave_repeat.csv"), true);
}

fn check_hero(data: &str, repeat: bool) {
    let (reference_seed, model_seed, trials) = if repeat {
        (49793090, 50000000, 20000)
    } else {
        (47793090, 48000000, 5000)
    };
    let mut max = [0_f64; 8];
    let mut count = 0;
    for (row, line) in data.lines().skip(1).enumerate() {
        let i = if repeat { [23, 26][row] } else { row };
        let mut v: Vec<f64> = line.split(',').map(|x| x.parse().unwrap()).collect();
        assert_eq!(v.len(), 20);
        // Both parents emit spell 446005. Sum their separate SimC buckets.
        v[7] += v[18];
        v[14] += v[19];
        let waves = i >= 15;
        let t = i / 5 % 3;
        let n = [2, 5, 8, 12, 24][i % 5];
        assert_eq!(
            v[..4],
            [
                f64::from(waves),
                t as f64,
                n as f64,
                (reference_seed + i) as f64
            ]
        );
        let mut ranks = vec![
            (112298, 1),
            (112300, 1),
            (112279, 1),
            (112301, 1),
            (136451, 1),
            (137472, 1),
            (117411, 1),
            (117381, 1),
            (117385, 1),
        ];
        if t >= 1 {
            ranks.push((117406, 1));
        }
        if t == 2 {
            ranks.extend([(117407, 1), (117417, 1)]);
        }
        let p = RagePlan::cleave_execute_control(
            CombatStats::probe(),
            868.,
            [Weapon {
                speed_ms: 3600,
                average: 335.5,
            }; 2],
            &ranks,
        )
        .unwrap();
        let fight = encounter(n, waves);
        let mut log = Log([0.; 12], waves.then_some(10000), [0; 4]);

        let mut casts = 0;
        let mut uptime = [0u64; 2];
        for j in 0..trials {
            let mut a = p.start(model_seed + i as u64, j);
            fight.run(&mut a, &mut log).unwrap();
            casts += a.execute.casts;
            uptime[0] += a.executioner_ms();
            uptime[1] += a.imminent_ms();
        }
        let mut errors = [0.; 8];
        let sums = [
            log.0.iter().sum(),
            log.0[10],
            log.0[11],
            log.0[7],
            log.0[8],
            log.0[9],
            log.0[6],
            log.0[5],
        ];
        for (k, (sum, reference)) in sums
            .into_iter()
            .zip(std::iter::once(&v[4]).chain(&v[6..13]))
            .enumerate()
        {
            if *reference == 0. {
                assert_eq!(sum, 0.);
                continue;
            }
            errors[k] = 100. * (sum / (90. * trials as f64 * reference) - 1.);
            assert!(errors[k].is_finite());
            max[k] = max[k].max(errors[k].abs());
        }
        let timing = std::array::from_fn::<_, 3, _>(|k| {
            [log.2[2], log.2[3], casts][k] as f64 / trials as f64 - v[13 + k]
        });
        let delta = std::array::from_fn::<_, 2, _>(|k| {
            uptime[k] as f64 / (900. * trials as f64) - v[16 + k]
        });
        println!("hero {i} {errors:.3?} {timing:.4?} {delta:.3?}");
        count += 1;
    }
    println!("hero maxima {max:?}");
    assert_eq!(count, if repeat { 2 } else { 30 });
    assert!(max[0] <= 0.5 && max[1..].iter().all(|&x| x < 2.));
}

#[derive(Default)]
struct Cooldowns {
    rest: Log,
    damage: [f64; 5],
    hits: [usize; 3],
    casts: usize,
    last: Option<Ms>,
}

impl Sink for Cooldowns {
    fn record(&mut self, now: Ms, e: Event) {
        let i = match e.spell {
            50622 => {
                if self.last.is_none_or(|t| now - t > 1000) {
                    self.casts += 1;
                }
                self.last = Some(now);
                0
            }
            95738 => {
                assert_eq!(self.last, Some(now));
                1
            }
            107570 => {
                assert_eq!(e.target, 1);
                2
            }
            385060 | 385062 => 3,
            385061 => 4,
            _ => return self.rest.record(now, e),
        };
        self.rest.check_target(now, e.target);
        if i < 3 {
            self.hits[i] += 1;
        }
        self.damage[i] += e.amount;
    }
}

#[test]
fn live_slayer_cooldowns() {
    check_cooldowns(include_str!("cleave_storm.csv"), false);
}

#[test]
fn live_early_waves() {
    check_cooldowns(include_str!("cleave_early.csv"), true);
}

fn check_cooldowns(data: &str, early: bool) {
    let mut max = [0_f64; 13];
    let mut count = 0;
    for (row, line) in data.lines().skip(1).enumerate() {
        let i = if early { row + 20 } else { row };
        let (reference, model, trials) = if early {
            (53793090, 54000000, 10000)
        } else if i >= 12 {
            (55793090, 56000000, if i == 17 { 80000 } else { 20000 })
        } else {
            (51793090, 52000000, 5000)
        };
        let v: Vec<f64> = line.split(',').map(|x| x.parse().unwrap()).collect();
        assert_eq!(v.len(), 23);
        let waves = i >= 12;
        let n = [2, 5, 9, 24][i % 4];
        let t = i / 4 % 3;
        assert_eq!(
            v[..4],
            [f64::from(waves), t as f64, n as f64, (reference + i) as f64]
        );
        let mut ranks = vec![
            (112298, 1),
            (112300, 1),
            (112279, 1),
            (112301, 1),
            (136451, 1),
            (137472, 1),
            (117411, 1),
            (117381, 1),
            (117385, 1),
            (117406, 1),
            (117407, 1),
            (117417, 1),
            (117383, 1),
            (112284, 1),
            (112198, 1),
        ];
        if t >= 1 {
            ranks.push((136735, 1));
        }
        if t == 2 {
            ranks.push((136074, 1));
        }
        let p = RagePlan::cleave_execute_control(
            CombatStats::probe(),
            868.,
            [Weapon {
                speed_ms: 3600,
                average: 335.5,
            }; 2],
            &ranks,
        )
        .unwrap();
        let first = waves.then_some(if early { 3000 } else { 10000 });
        let fight = schedule(n, first);
        let mut log = Cooldowns::default();
        log.rest.1 = first;

        let mut rage = 0.;
        let mut background = 0;
        for j in 0..trials {
            log.last = None;
            let mut a = p.start(model + i as u64, j);
            fight.run(&mut a, &mut log).unwrap();
            rage += a.gained;
            background += a.unhinged.iter().sum::<usize>();
        }
        assert_eq!(log.hits[0], log.hits[1]);
        let d = log.rest.0;
        let total = log.damage.iter().sum::<f64>() + d.iter().sum::<f64>();
        let sums = [
            total,
            log.damage[0],
            log.damage[1],
            log.damage[2],
            d[10],
            d[5],
            d[6],
            d[9],
            d[4],
            log.damage[3],
            log.damage[4],
            d[1],
            d[11],
        ];
        let mut errors = [0.; 13];
        for (k, col) in [4, 6, 7, 8, 13, 14, 15, 16, 17, 18, 19, 20, 21]
            .into_iter()
            .enumerate()
        {
            if v[col] == 0. {
                assert_eq!(sums[k], 0.);
                continue;
            }
            errors[k] = 100. * (sums[k] / (90. * trials as f64 * v[col]) - 1.);
            assert!(errors[k].is_finite());
            max[k] = max[k].max(errors[k].abs());
        }
        let timing = std::array::from_fn::<_, 5, _>(|k| {
            [
                log.casts as f64,
                log.hits[0] as f64,
                log.hits[2] as f64,
                rage,
                background as f64,
            ][k] / trials as f64
                - v[[9, 10, 11, 12, 22][k]]
        });
        println!("storm {i} {errors:.3?} {timing:.4?}");
        count += 1;
    }
    println!("storm maxima {max:?}");
    assert_eq!(count, if early { 4 } else { 24 });
    assert!(max[0] <= 0.5 && max[1..].iter().all(|&x| x < 2.));
}
