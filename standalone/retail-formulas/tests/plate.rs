use retail_combat::{Encounter, Event, Ms, Phase, Sink};
use retail_formulas::fury::controlled::{
    rage::{PlateEffects, PlateSlots, RagePlan, SlayerTalents, Weapon},
    ProbeRace,
};

#[derive(Default)]
struct Log {
    total: f64,
    rampage: f64,
    odyn: f64,
    casts: u32,
    ticks: u32,
}
impl Sink for Log {
    fn record(&mut self, _: Ms, e: Event) {
        self.total += e.amount;
        match e.spell {
            184707 | 184709 | 201363 | 201364 => self.rampage += e.amount,
            385060..=385062 => {
                self.odyn += e.amount;
                if e.spell == 385062 {
                    self.casts += 1;
                }
                if e.spell == 385060 {
                    self.ticks += 1;
                }
            }
            _ => (),
        }
    }
}

const MID1: &str = include_str!("../../fury-poc/inputs/MID1.simc");

#[test]
fn plate() {
    let tree = SlayerTalents::from_profile(MID1).unwrap();
    let race = ProbeRace::from_profile(MID1).unwrap();
    let rows: Vec<_> = include_str!("plate.csv").lines().skip(1).collect();
    assert_eq!(rows.len(), 12);
    let mut max = 0_f64;
    let mut gains = 0.;
    for pair in rows.chunks_exact(2) {
        let mut base = None;
        for line in pair {
            let v: Vec<f64> = line.split(',').map(|s| s.parse().unwrap()).collect();
            let plan = prepare(
                &tree,
                race,
                false,
                false,
                false,
                v[0] as usize,
                v[1] == 1.,
                v[2] as usize,
                &v[3..7],
            );
            let fight = Encounter::new(vec![Phase {
                duration: (v[9] * 1000.) as u64,
                enemies: vec![1],
                moving: false,
                in_melee: true,
            }])
            .unwrap();
            let mut log = Log::default();
            let mut sums = [0.; 3];
            let n = 10000;
            for i in 0..n {
                let mut a = plan.start(7700571, i);
                fight.run(&mut a, &mut log).unwrap();
                sums[0] += a.gained;
                sums[1] += a.rampages as f64;
                sums[2] += a.berserk_ms as f64 / (10. * v[9]);
            }
            let [rage, ramp, berserk] = sums.map(|x| x / n as f64);
            let sec = n as f64 * v[9];
            let dps = log.total / sec;
            let err = 100. * (dps / v[11] - 1.);
            let casts = log.casts as f64 / n as f64;
            let ticks = (log.ticks - log.casts) as f64 / n as f64;
            let odyn = v[18] + v[19] + v[20];
            println!("{} {} {} dps {dps:.3} err {err:.5} rage {:.3} ramp {:.3} dmg {:.3} casts {:.4} ticks {:.4} odyn {:.3} berserk {:.3}",v[0],v[1],v[2],rage-v[13],ramp-v[14],log.rampage/sec-v[15],casts-v[16],ticks-v[17],log.odyn/sec-odyn,berserk-v[21]);
            assert!(
                err.is_finite()
                    && (rage - v[13]).abs() < 5.
                    && (ramp - v[14]).abs() < 0.15
                    && (berserk - v[21]).abs() < 0.15
            );
            assert!(
                (log.rampage / sec / v[15] - 1.).abs() < 0.01
                    && (log.odyn / sec / odyn - 1.).abs() < 0.015
            );
            assert!((casts - v[16]).abs() < 0.03 && (ticks - v[17]).abs() < 0.1);
            max = max.max(err.abs());
            if let Some((model, sim)) = base {
                let delta: f64 = 100. * (dps / model - v[11] / sim);
                assert_eq!(dps > model, v[11] > sim);
                println!("gain {delta:.5}");
                gains += delta.abs();
            } else {
                base = Some((dps, v[11]));
            }
        }
    }
    println!("max {max:.6}, gain {:.6}", gains / 6.);
    assert!(max <= 0.5 && gains / 6. <= 0.2);
}

fn prepare(
    tree: &SlayerTalents,
    race: ProbeRace,
    jade: bool,
    glove: bool,
    lining: bool,
    pieces: usize,
    reverse: bool,
    extra: usize,
    expected: &[f64],
) -> RagePlan {
    let mut strength = 124. + 136.;
    let mut ratings = [81., 137., 184., 0.];
    let mut armor = 0.;
    let mut ids = [0; 8];
    let mut enabled = 0;
    for (i, row) in include_str!("equipped_items.csv")
        .lines()
        .skip(if jade { 17 } else { 1 })
        .take(8 + 2 * extra)
        .enumerate()
    {
        let cols: Vec<_> = row.splitn(15, ',').collect();
        assert_eq!(cols[0], if jade { "MID2" } else { "MID1" });
        let stat = |k: usize| cols[k].parse::<f64>().unwrap();
        if i < 8 {
            assert_eq!(cols[4], "1");
            ids[i] = stat(2) as u32;
            if cols[5] == if jade { "2067" } else { "1990" } {
                // Suppress a threshold without changing the item stats.
                if enabled >= pieces {
                    ids[i] = 1 + i as u32;
                }
                enabled += 1;
            }
        }
        strength += stat(7);
        for j in 0..4 {
            ratings[j] += stat(8 + j);
        }
        armor += stat(12) + stat(13);
    }
    assert_eq!(ratings, expected);
    // The MID2 control omits the strength gem on the helmet.
    if jade {
        strength -= 23.;
    }
    let mut dps = [93.32467651367188, 102.43816375732422];
    let mut weapons = [335.5, 368.5].map(|average| Weapon {
        speed_ms: 3600,
        average,
    });
    if reverse {
        dps.reverse();
        weapons.reverse();
    }
    let (stats, ap) = race.stats(strength, ratings, dps).unwrap();
    if lining {
        let options = |level| PlateEffects {
            voidclaw_level: glove.then_some(289),
            arcanoweave_level: Some(level),
        };
        assert!(tree
            .prepare_with_effects(stats, ap, weapons, armor, PlateSlots(ids), options(284))
            .is_err());
        return tree
            .prepare_with_effects(stats, ap, weapons, armor, PlateSlots(ids), options(285))
            .unwrap();
    }
    if glove {
        assert!(tree
            .prepare_with_voidclaw(stats, ap, weapons, armor, PlateSlots(ids), 288)
            .is_err());
        return tree
            .prepare_with_voidclaw(stats, ap, weapons, armor, PlateSlots(ids), 289)
            .unwrap();
    }
    tree.prepare_with_plate(stats, ap, weapons, armor, PlateSlots(ids))
        .unwrap()
}

#[derive(Default)]
struct JadeLog {
    total: f64,
    blows: f64,
    blood: f64,
    auto: f64,
}
impl Sink for JadeLog {
    fn record(&mut self, _: Ms, e: Event) {
        self.total += e.amount;
        match e.spell {
            96103 | 85384 | 335098 | 335100 => self.blows += e.amount,
            23881 | 335096 => self.blood += e.amount,
            0 => self.auto += e.amount,
            _ => (),
        }
    }
}

#[test]
fn jade() {
    let tree = SlayerTalents::from_profile(MID1).unwrap();
    let race = ProbeRace::from_profile(MID1).unwrap();
    let rows: Vec<_> = include_str!("jade.csv").lines().skip(1).collect();
    assert_eq!(rows.len(), 6);
    let mut max = 0_f64;
    let mut gains = 0.;
    for pair in rows.chunks_exact(2) {
        let mut base = None;
        for line in pair {
            let v: Vec<f64> = line.split(',').map(|s| s.parse().unwrap()).collect();
            let plan = prepare(
                &tree,
                race,
                true,
                false,
                false,
                v[0] as usize,
                v[1] == 1.,
                0,
                &v[2..6],
            );
            let fight = Encounter::new(vec![Phase {
                duration: (v[8] * 1000.) as u64,
                enemies: vec![1],
                moving: false,
                in_melee: true,
            }])
            .unwrap();
            let mut log = JadeLog::default();
            let mut sums = [0.; 5];
            let n = 10000;
            for i in 0..n {
                let mut a = plan.start(7700777, i);
                fight.run(&mut a, &mut log).unwrap();
                for (s, x) in sums.iter_mut().zip([
                    a.gained,
                    a.rampages as f64,
                    a.rotation.reck_ms as f64 / (10. * v[8]),
                    a.rotation.jade_ms as f64 / (10. * v[8]),
                    a.wild_ms as f64 / (10. * v[8]),
                ]) {
                    *s += x;
                }
            }
            let [rage, ramp, reck, jade, wild] = sums.map(|x| x / n as f64);
            let sec = n as f64 * v[8];
            let dps = log.total / sec;
            let err = 100. * (dps / v[10] - 1.);
            println!("{} {} dps {dps:.3} err {err:.5} rage {:.3} ramp {:.3} reck {:.3} jade {:.3} blows {:.3} blood {:.3} auto {:.3} wild {:.3}",v[0],v[1],rage-v[12],ramp-v[13],reck-v[14],jade-v[15],log.blows/sec-v[16],log.blood/sec-v[17],log.auto/sec-v[18],wild-v[19]);
            assert!(
                err.is_finite()
                    && (rage - v[12]).abs() < 5.
                    && (ramp - v[13]).abs() < 0.15
                    && (reck - v[14]).abs() < 0.15
                    && (jade - v[15]).abs() < 0.15
                    && (wild - v[19]).abs() < 0.3
            );
            for (amount, reference) in [log.blows, log.blood, log.auto].into_iter().zip(&v[16..19])
            {
                assert!((amount / sec / reference - 1.).abs() < 0.01);
            }
            max = max.max(err.abs());
            if let Some((model, sim)) = base {
                let delta: f64 = 100. * (dps / model - v[10] / sim);
                println!("gain {delta:.5}");
                gains += delta.abs();
            } else {
                base = Some((dps, v[10]));
            }
        }
    }
    println!("max {max:.6}, gain {:.6}", gains / 3.);
    assert!(max <= 0.5 && gains / 3. <= 0.2);
}

#[derive(Default)]
struct GloveLog {
    damage: f64,
    glove: f64,
    events: u32,
}
impl Sink for GloveLog {
    fn record(&mut self, _: Ms, e: Event) {
        self.damage += e.amount;
        if e.spell == 253797 {
            self.glove += e.amount;
            self.events += 1;
        }
    }
}

#[test]
fn voidclaw() {
    let tree = SlayerTalents::from_profile(MID1).unwrap();
    let race = ProbeRace::from_profile(MID1).unwrap();
    let rows: Vec<_> = include_str!("voidclaw.csv").lines().skip(1).collect();
    assert_eq!(rows.len(), 4);
    let mut max = 0_f64;
    let mut proc_error = 0_f64;
    for line in rows {
        let v: Vec<f64> = line.split(',').map(|s| s.parse().unwrap()).collect();
        let plan = prepare(
            &tree,
            race,
            false,
            true,
            false,
            4,
            v[0] == 1.,
            v[1] as usize,
            &v[2..6],
        );
        let fight = Encounter::new(vec![Phase {
            duration: (v[6] * 1000.) as u64,
            enemies: vec![1],
            moving: false,
            in_melee: true,
        }])
        .unwrap();
        let n = 10000;
        let mut log = GloveLog::default();
        for i in 0..n {
            let mut a = plan.start(7700778, i);
            fight.run(&mut a, &mut log).unwrap();
        }
        let dps = log.damage / n as f64 / v[6];
        let proc = log.glove / n as f64 / v[6];
        let count = log.events as f64 / n as f64;
        let err = 100. * (dps / v[8] - 1.);
        println!(
            "{} {} dps {dps:.3} err {err:.5} glove {proc:.3} vs {:.3} procs {count:.4} vs {:.4}",
            v[0], v[1], v[10], v[11]
        );
        assert!(err.is_finite() && proc > 0.);
        max = max.max(err.abs());
        proc_error = proc_error
            .max((proc / v[10] - 1.).abs())
            .max((count / v[11] - 1.).abs());
    }
    assert!(max <= 0.5 && proc_error < 0.015);
}

#[test]
fn lining() {
    let tree = SlayerTalents::from_profile(MID1).unwrap();
    let race = ProbeRace::from_profile(MID1).unwrap();
    let parse = |line: &str| {
        line.split(',')
            .map(|s| s.parse::<f64>().unwrap())
            .collect::<Vec<_>>()
    };
    let rows: Vec<_> = include_str!("lining.csv")
        .lines()
        .skip(1)
        .map(parse)
        .collect();
    assert_eq!(rows.len(), 8);
    let mut gain = 0.;
    let mut max = 0_f64;
    let mut components = 0_f64;
    for (i, v) in rows.iter().enumerate() {
        let main = v[0] == 1.;
        let extra = v[1] as usize;
        let glove = v[2] == 1.;
        assert_eq!(4 * usize::from(main) + 2 * extra + usize::from(glove), i);
        let baseline = if glove {
            include_str!("voidclaw.csv")
                .lines()
                .skip(1)
                .map(parse)
                .find(|b| b[..2] == v[..2])
                .unwrap()[8]
        } else {
            include_str!("plate.csv")
                .lines()
                .skip(1)
                .map(parse)
                .find(|b| b[0] == 4. && b[1..3] == v[..2])
                .unwrap()[11]
        };
        let build = |lining| prepare(&tree, race, false, glove, lining, 4, main, extra, &v[3..7]);
        let base = build(false);
        let plan = build(true);
        let fight = Encounter::new(vec![Phase {
            duration: (v[7] * 1000.) as u64,
            enemies: vec![1],
            moving: false,
            in_melee: true,
        }])
        .unwrap();
        let mut sums = [0.; 3];
        let mut log = GloveLog::default();
        let mut control = GloveLog::default();
        let n = 10000;
        for trial in 0..n {
            let mut a = plan.start(7700779, trial);
            let mut b = base.start(7700779, trial);
            fight.run(&mut a, &mut log).unwrap();
            fight.run(&mut b, &mut control).unwrap();
            let (start, refresh, uptime) = a.insight().unwrap();
            sums[0] += uptime as f64 / (10. * v[7]);
            sums[1] += start as f64;
            sums[2] += refresh as f64;
            assert_eq!(a.rampages, b.rampages);
        }
        assert_eq!(log.glove, control.glove);
        assert!(log.damage > control.damage);
        let [up, start, refresh] = sums.map(|x| x / n as f64);
        let dps = log.damage / n as f64 / v[7];
        let err = 100. * (dps / v[9] - 1.);
        let delta = 100. * (log.damage / control.damage - 1.);
        let actual = 100. * (v[9] / baseline - 1.);
        println!("{i} dps {dps:.3} err {err:.5} delta {delta:.5} sim {actual:.5} uptime {up:.4} starts {start:.4} refresh {refresh:.4}");
        assert!(err.is_finite() && actual.is_finite());
        max = max.max(err.abs());
        gain += (delta - actual).abs();
        components = components
            .max((up - v[11]).abs())
            .max(10. * (start - v[12]).abs())
            .max(10. * (refresh - v[13]).abs());
    }
    println!(
        "max {max:.5} gain {:.5} components {components:.5}",
        gain / 8.
    );
    assert!(max <= 0.5 && gain / 8. <= 0.2 && components < 1.);
}
