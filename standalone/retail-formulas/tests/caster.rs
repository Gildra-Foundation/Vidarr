use retail_formulas::caster::Direct;
use std::collections::BTreeSet;

#[test]
fn native_openers() {
    let mut keys = BTreeSet::new();
    let mut outcomes = BTreeSet::new();
    for row in include_str!("caster.tsv").lines().skip(1) {
        let s: Vec<_> = row.split('\t').collect();
        let n = |i: usize| s[i].parse::<u64>().unwrap();
        let f = |i: usize| s[i].parse::<f64>().unwrap();
        assert!(keys.insert((s[0], n(1), n(2), n(3))));
        let cast = Direct::opening(s[0], n(1) == 1, n(2) as u32).unwrap();
        let a = cast.stats;
        assert_eq!(u64::from(cast.spell), n(4));
        for (i, x) in [
            a.intellect as f64,
            a.power,
            a.cast_speed,
            a.crit,
            a.versatility,
        ]
        .into_iter()
        .enumerate()
        {
            assert!((x - f(i + 5)).abs() < 1e-12, "{row} field {i} got {x}");
        }
        assert_eq!(
            [cast.cast, cast.gcd, cast.cast + cast.flight, cast.cooldown],
            [n(10), n(11), n(12), n(13)],
            "{row}"
        );
        assert_eq!(cast.insanity, f(14));
        assert!(matches!(s[15], "hit" | "crit"));
        outcomes.insert((s[0], n(1), s[15]));
        let d = cast.damage(s[15] == "crit");
        assert!((d - f(16)).abs() < 1e-5, "{row} got {d}");
        assert!(
            (cast.expected() - (cast.hit * (1. - a.crit) + cast.damage(true) * a.crit)).abs()
                < 1e-9
        );
    }
    assert_eq!((keys.len(), outcomes.len()), (272, 16));
}

#[test]
fn rejects_other_builds_and_distances() {
    assert!(Direct::opening("MID2_Hunter_Marksmanship", false, 30).is_err());
    for distance in [0, 41] {
        assert!(Direct::opening("MID2_Mage_Fire", true, distance).is_err());
    }
}

use retail_combat::{Encounter, Event, Phase, Sink};
use retail_formulas::{caster::Series, ratings::Ratings};

fn control(
    spec: u16,
    haste: u32,
    source: retail_combat::Unit,
) -> Result<Series, retail_formulas::Error> {
    Series::dwarf(
        spec,
        2600,
        Ratings::secondary([800., haste.into(), 0., 123.]),
        30,
        source,
    )
}

#[test]
fn raw_inputs_are_independent_of_fixtures() {
    let cast = |int, ratings, yards| Series::dwarf(265, int, ratings, yards, 7);
    let base = cast(0, Ratings::default(), 10).unwrap().cast();
    let extra = cast(100, Ratings::default(), 40).unwrap().cast();
    assert_eq!(extra.stats.power, base.stats.power + 100.);
    assert_eq!((base.flight, extra.flight), (500, 2000));
    assert!((extra.hit / base.hit - extra.stats.power / base.stats.power).abs() < 1e-12);
    assert!(cast(u32::MAX, Ratings::default(), 30).is_err());
    assert!(cast(0, Ratings::secondary([-1., 0., 0., 0.]), 30).is_err());
}

#[derive(Default)]
struct Log(Vec<(u64, Event)>);
impl Sink for Log {
    fn record(&mut self, at: u64, event: Event) {
        self.0.push((at, event))
    }
}
fn phase(duration: u64, moving: bool, enemies: &[u32]) -> Phase {
    Phase {
        duration,
        moving,
        enemies: enemies.to_vec(),
        in_melee: false,
    }
}
#[test]
fn series_matches_timing_and_mean_direct_damage() {
    let fight = Encounter::new(vec![phase(40000, false, &[1])]).unwrap();
    let mut cases = std::collections::BTreeMap::new();
    for (i, row) in include_str!("caster_series.tsv")
        .lines()
        .skip(1)
        .enumerate()
    {
        let mut fields = row.split('\t');
        let spec = fields.next().unwrap().parse().unwrap();
        let haste: u32 = fields.next().unwrap().parse().unwrap();

        assert_eq!(
            fields.next().unwrap().parse::<usize>().unwrap(),
            368000000 + i
        );
        let reference = fields.next().unwrap().parse::<f64>().unwrap();
        let count = fields.next().unwrap().parse::<f64>().unwrap();
        let mastery = if spec == 64 { 800. } else { 0. };
        let mut actor = Series::dwarf(
            spec,
            2600,
            Ratings::secondary([800., f64::from(haste), mastery, 123.]),
            30,
            7,
        )
        .unwrap();
        let mut log = Log::default();
        fight.run(&mut actor, &mut log).unwrap();
        assert_eq!(actor.executes() as f64, count);
        assert_eq!(log.0.len(), fields.clone().count());
        for ((time, hit), trace) in log.0.iter().zip(fields) {
            let mut parts = trace.split(',');
            assert_eq!(*time, parts.next().unwrap().parse::<u64>().unwrap());
            let crit = parts.next().unwrap() == "crit";
            assert!(
                (actor.cast().damage(crit) - parts.next().unwrap().parse::<f64>().unwrap()).abs()
                    < 1e-5
            );
            assert_eq!(hit.amount, actor.cast().expected());
        }
        let total = log.0.iter().map(|(_, x)| x.amount).sum::<f64>();
        assert!((total - actor.stationary_damage(40000)).abs() < 1e-7);
        let error = 100. * (total / 40. / reference - 1.);
        println!("{spec} {haste} {} {error:.5}%", total / 40.);
        assert!(error.abs() <= 0.5);
        assert!(cases
            .insert((spec, haste), (total / 40., reference))
            .is_none());
    }
    assert_eq!(cases.len(), 20);
    for spec in [63, 258, 265, 266, 64] {
        let (base, sim_base) = cases[&(spec, 0)];
        let mut absolute = 0.;
        for haste in [800, 1561, 2000] {
            let (dps, sim) = cases[&(spec, haste)];
            absolute += 100. * (dps / base - sim / sim_base).abs();
        }
        println!("{spec} gain MAE {:.5} pp", absolute / 3.);
        assert!(absolute / 3. <= 0.2);
    }
}

#[test]
fn movement_and_target_identity() {
    let run = |phases| {
        let mut log = Log::default();
        Encounter::new(phases)
            .unwrap()
            .run(&mut control(63, 0, 7).unwrap(), &mut log)
            .unwrap();
        log.0
            .into_iter()
            .map(|(t, e)| (t, e.target))
            .collect::<Vec<_>>()
    };
    assert_eq!(
        run(vec![phase(1800, false, &[1]), phase(1000, true, &[1])]),
        [(2416, 1)]
    );
    // The second cast started at 1750. A target loss cancels that cast
    // and the old missile, but leaves the GCD running through 3250.
    assert!(run(vec![phase(1800, false, &[1]), phase(3866, false, &[2])]).is_empty());
    assert_eq!(
        run(vec![phase(1800, false, &[1]), phase(3867, false, &[2])]),
        [(5666, 2)]
    );
    assert_eq!(
        run(vec![
            phase(800, false, &[1]),
            phase(1000, true, &[1]),
            phase(3000, false, &[1])
        ]),
        [(4216, 1)]
    );
    assert!(run(vec![phase(1800, false, &[1]), phase(1000, false, &[])]).is_empty());
    assert!(run(vec![phase(2416, false, &[1])]).is_empty());
}

#[test]
fn overlapping_bolts_expire_together_on_target_loss() {
    // At 2964 ms two casts have finished. Neither projectile has landed.
    let mut log = Log::default();
    Encounter::new(vec![
        phase(2970, false, &[1]),
        phase(1800, true, &[2]),
        phase(3000, false, &[2]),
    ])
    .unwrap()
    .run(&mut control(265, 1561, 7).unwrap(), &mut log)
    .unwrap();
    assert_eq!(log.0.len(), 1);
    assert_eq!((log.0[0].0, log.0[0].1.target), (7752, 2));
}

#[test]
fn frostbolt_base_mastery() {
    let cast = control(64, 1561, 7).unwrap().cast();
    assert_eq!(cast.spell, 116);
    assert_eq!(cast.stats.mastery_points, 8.);
    assert_eq!(cast.cast + cast.flight, 2154);
    assert!((cast.hit - 10818.566890).abs() < 1e-5);
}
