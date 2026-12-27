use retail_combat::{Encounter, Event, Ms, Phase, Sink};
use retail_formulas::enchants::Hunt;
use retail_formulas::fury::controlled::{
    rage::{EquipmentEffects, PlateSlots, RagePlan, SlayerTalents, Weapon},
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
                Setup::default(),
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

#[derive(Clone, Copy, Default)]
struct Setup {
    mid2: Option<bool>,
    ulatek: bool,
    venom: bool,
    guillotine: bool,
    trinkets: u8,
    hunt: Option<Hunt>,
    jade: bool,
    glove: bool,
    lining: bool,
    rings: Option<[u32; 2]>,
    enchants: [Option<u32>; 2],
}

fn prepare(
    tree: &SlayerTalents,
    race: ProbeRace,
    setup: Setup,
    pieces: usize,
    reverse: bool,
    extra: usize,
    expected: &[f64],
) -> RagePlan {
    let Setup {
        mid2,
        ulatek,
        venom,
        guillotine,
        trinkets,
        hunt,
        jade,
        glove,
        lining,
        rings,
        enchants,
    } = setup;
    let mut strength = 124. + 136.;
    let mut ratings = [81., 137., 184., 0.];
    if hunt.is_some() {
        ratings = [81., 113., 197., 0.];
        strength = 124. + 119.;
    }
    if venom {
        ratings = [180., 131., 160., 0.];
        strength = 207. + 183.;
    }
    if ulatek {
        ratings[0] += 149.;
    }
    if guillotine {
        strength += 197.;
    }
    let mut armor = 0.;
    if trinkets & 1 != 0 {
        ratings[2] += 117.;
    }
    if trinkets & 2 != 0 {
        strength += 118.;
    }
    let mut ids = [0; 8];
    let mut enabled = 0;
    for (i, row) in include_str!("equipped_items.csv")
        .lines()
        .skip(if jade { 17 } else { 1 })
        .take(12)
        .enumerate()
        .filter(|(i, _)| *i < 8 + 2 * extra || (*i >= 10 && rings.is_some()))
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
    if jade && mid2.is_none() {
        strength -= 23.;
    }
    let mut dps = [93.32467651367188, 102.43816375732422];
    let mut weapons = [335.5, 368.5].map(|average| Weapon {
        speed_ms: 3600,
        average,
    });
    if hunt.is_some() {
        dps[1] = 89.91050720214844;
        weapons[1].average = 323.5;
    }
    if venom {
        dps = [155.79563903808594, 138.02268981933594];
        weapons[0].average = 560.5;
        weapons[1].average = 496.5;
    }
    if reverse {
        dps.reverse();
        weapons.reverse();
    }
    let (stats, ap) = race.stats(strength, ratings, dps).unwrap();
    let effects = EquipmentEffects {
        venomcursed: Default::default(),
        opening_potion: false,
        keeper_level: None,
        mid2,
        ulatek_level: ulatek.then_some(344),
        ritual_level: venom.then_some(331),
        venomfang_level: venom.then_some(344),
        guillotine_level: guillotine.then_some(344),
        trinkets: [
            (trinkets & 1 != 0).then_some((249343, 289)),
            (trinkets & 2 != 0).then_some((249342, 289)),
        ],
        hunt,
        weapon_enchants: enchants,
        voidclaw_level: glove.then_some(289),
        arcanoweave_level: if mid2.is_some() {
            Some(331)
        } else {
            lining.then_some(285)
        },
        ring_enchants: rings.unwrap_or_default().map(|id| (id != 0).then_some(id)),
    };
    let plan =
        |settings| tree.prepare_with_effects(stats, ap, weapons, armor, PlateSlots(ids), settings);
    if glove {
        assert!(plan(EquipmentEffects {
            voidclaw_level: Some(288),
            ..effects
        })
        .is_err());
    }
    if lining {
        assert!(plan(EquipmentEffects {
            arcanoweave_level: Some(284),
            ..effects
        })
        .is_err());
    }
    plan(effects).unwrap()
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
                Setup {
                    jade: true,
                    ..Setup::default()
                },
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
            Setup {
                glove: true,
                ..Setup::default()
            },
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
        let build = |lining| {
            prepare(
                &tree,
                race,
                Setup {
                    glove,
                    lining,
                    ..Setup::default()
                },
                4,
                main,
                extra,
                &v[3..7],
            )
        };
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

#[derive(Default)]
struct RingLog {
    total: f64,
    parts: [f64; 14],
}
impl Sink for RingLog {
    fn record(&mut self, _: Ms, e: Event) {
        self.total += e.amount;
        let part = match e.spell {
            0 => 0,
            184707 | 184709 | 201363 | 201364 => 1,
            96103 | 85384 | 335098 | 335100 => 2,
            113344 => 3,
            280849 => 4,
            163558 => 5,
            253797 => 6,
            1306604 => 7,
            1306624 => 8,
            1306635 => 9,
            1306639 => 10,
            1305374 => 11,
            1286970 => 12,
            1287663 => 13,
            _ => return,
        };
        self.parts[part] += e.amount;
    }
}

#[test]
fn rings() {
    let rows =
        std::fs::read_to_string(concat!(env!("CARGO_MANIFEST_DIR"), "/tests/rings.csv")).unwrap();
    let rows: Vec<_> = rows
        .lines()
        .skip(1)
        .map(|s| {
            s.split(',')
                .map(|x| x.parse::<f64>().unwrap())
                .collect::<Vec<_>>()
        })
        .collect();
    assert_eq!(rows.len(), 8);
    for (season, group) in rows.chunks_exact(4).enumerate() {
        let jade = season == 1;
        let profile = if jade {
            include_str!("../../fury-poc/inputs/MID2.simc")
        } else {
            MID1
        };
        let race = ProbeRace::from_profile(profile).unwrap();
        let text = profile
            .lines()
            .filter(|s| !s.starts_with("omnium_talents="))
            .collect::<Vec<_>>()
            .join("\n");
        let tree = SlayerTalents::from_profile(&text).unwrap();
        let mut baseline = None;
        let mut gain = 0.;
        let mut max = 0_f64;
        let mut parts = 0_f64;
        for (v, keys) in group
            .iter()
            .zip([[0, 0], [7967, 0], [7967, 7966], [7967, 7967]])
        {
            assert_eq!(v[0], (season + 1) as f64);
            assert_eq!(v[1..3], keys.map(f64::from));
            let plan = prepare(
                &tree,
                race,
                Setup {
                    jade,
                    glove: !jade,
                    lining: !jade,
                    rings: Some(keys),
                    ..Default::default()
                },
                4,
                false,
                usize::from(!jade),
                &v[3..7],
            );
            let fight = Encounter::new(vec![Phase {
                duration: (v[7] * 1000.) as u64,
                enemies: vec![1],
                moving: false,
                in_melee: true,
            }])
            .unwrap();
            let n = 10000;
            let mut log = RingLog::default();
            let mut wild = 0;
            let mut tier = 0;
            for i in 0..n {
                let mut a = plan.start(7700780, i);
                fight.run(&mut a, &mut log).unwrap();
                wild += a.wild_ms;
                tier += a.rotation.jade_ms;
            }
            let sec = n as f64 * v[7];
            let dps = log.total / sec;
            let err = 100. * (dps / v[9] - 1.);
            assert!(err.is_finite());
            max = max.max(err.abs());
            let mut diffs = [0.; 7];
            for (i, (&value, reference)) in log
                .parts
                .iter()
                .zip(v[11..17].iter().chain([&v[19]]))
                .enumerate()
            {
                if *reference == 0. {
                    assert_eq!(value, 0.);
                    continue;
                }
                let diff = 100. * (value / sec / reference - 1.);
                assert!(diff.is_finite());
                parts = parts.max(diff.abs());
                diffs[i] = diff;
            }
            println!("MID{} {keys:?} dps {dps:.3} err {err:.5} components {diffs:.3?} wild {:.4} jade {:.4}",season+1,wild as f64/sec/10.-v[17],tier as f64/sec/10.-v[18]);
            if let Some((model, sim, w, t)) = baseline {
                assert_eq!((wild, tier), (w, t));
                let delta: f64 = 100. * (dps / model - v[9] / sim);
                gain += delta.abs();
            } else {
                baseline = Some((dps, v[9], wild, tier));
            }
        }
        println!("max {max:.5} gain {:.5} parts {parts:.5}", gain / 3.);
        assert!(max <= 0.5 && gain / 3. <= 0.2 && parts < 2.);
    }
}

#[test]
fn weapon_enchants() {
    let tree = SlayerTalents::from_profile(MID1).unwrap();
    let race = ProbeRace::from_profile(MID1).unwrap();
    let rows: Vec<_> = include_str!("weapon_enchants.csv")
        .lines()
        .skip(1)
        .map(|s| {
            s.split(',')
                .map(|x| x.parse::<f64>().unwrap())
                .collect::<Vec<_>>()
        })
        .collect();
    assert_eq!(rows.len(), 10);
    let mut totals = Vec::new();
    let mut gains = 0.;
    let mut max = 0_f64;
    let mut component = 0_f64;
    let mut timing = 0_f64;
    for (i, v) in rows.iter().enumerate() {
        let keys = [v[0] as u32, v[1] as u32];
        let plan = prepare(
            &tree,
            race,
            Setup {
                glove: true,
                lining: true,
                rings: Some([7967, 7967]),
                enchants: keys.map(|x| (x > 0).then_some(x)),
                ..Default::default()
            },
            4,
            false,
            1,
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
        let mut log = RingLog::default();
        let mut sums = [0.; 8];
        for t in 0..n {
            let mut a = plan.start(7700781, t);
            fight.run(&mut a, &mut log).unwrap();
            for (j, proc) in [a.mastery_proc, a.haste_proc].into_iter().enumerate() {
                if let Some(b) = proc {
                    sums[3 * j] += b.uptime as f64 / (10. * v[6]);
                    sums[3 * j + 1] += b.starts as f64;
                    sums[3 * j + 2] += b.refreshes as f64;
                }
            }
            sums[6] += a.white_swings as f64;
            sums[7] += a.rampages as f64;
        }
        let sec = n as f64 * v[6];
        let dps = log.total / sec;
        let err = 100. * (dps / v[8] - 1.);
        assert!(err.is_finite());
        max = max.max(err.abs());
        let delta = if i == 0 {
            0.
        } else {
            100. * (dps / totals[0] - v[8] / rows[0][8])
        };
        totals.push(dps);
        gains += delta.abs();
        let mut parts = [0.; 5];
        for (j, k) in [0, 1, 2, 3, 6].into_iter().enumerate() {
            parts[j] = 100. * (log.parts[k] / sec / v[18 + j] - 1.);
            assert!(parts[j].is_finite());
            component = component.max(parts[j].abs());
        }
        let diffs = std::array::from_fn::<_, 8, _>(|k| sums[k] / n as f64 - v[10 + k]);
        for (k, limit) in [1., 0.1, 0.1, 1., 0.1, 0.1, 0.6, 0.2]
            .into_iter()
            .enumerate()
        {
            timing = timing.max(diffs[k].abs() / limit);
        }
        println!("{keys:?} dps {dps:.3} err {err:.5} delta {delta:.5} timing {diffs:.3?} parts {parts:.3?}");
    }
    println!(
        "max {max:.5} gain {:.5} timing {timing:.4} parts {component:.4}",
        gains / 9.
    );
    assert_eq!(totals[3], totals[4]);
    assert!(max <= 0.5 && gains / 9. <= 0.2 && timing <= 1. && component < 2.);
}

#[test]
fn hunt() {
    let tree = SlayerTalents::from_profile(MID1).unwrap();
    let race = ProbeRace::from_profile(MID1).unwrap();
    let mut totals = Vec::new();
    let mut ratios = Vec::new();
    let mut max = 0_f64;
    let mut parts = 0_f64;
    let mut timing = 0_f64;
    for (i, row) in include_str!("hunt.csv").lines().skip(1).enumerate() {
        let v: Vec<f64> = row.split(',').map(|x| x.parse().unwrap()).collect();
        assert_eq!(i, v[0] as usize);
        let mut enchants = [Some(v[1] as u32), Some(v[2] as u32)];
        let reverse = v[3] == 1.;
        if reverse {
            enchants.reverse();
        }
        let plan = prepare(
            &tree,
            race,
            Setup {
                hunt: Some(match i {
                    0 => Hunt::Humanoid,
                    1 => Hunt::Beast,
                    _ => Hunt::Raid,
                }),
                glove: true,
                lining: true,
                rings: Some([7967; 2]),
                enchants,
                ..Default::default()
            },
            4,
            reverse,
            1,
            &v[4..8],
        );
        let fight = Encounter::new(vec![Phase {
            duration: (v[8] * 1000.) as u64,
            enemies: vec![1],
            moving: false,
            in_melee: true,
        }])
        .unwrap();
        let mut log = RingLog::default();
        let n = 10000;
        let mut sums = [0.; 6];
        for t in 0..n {
            let mut a = plan.start(7700782, t);
            fight.run(&mut a, &mut log).unwrap();
            let (mastery, hunt) = a.hunt_proc.unwrap();
            sums[usize::from(!mastery)] += hunt.uptime as f64 / (10. * v[8]);
            for (j, p) in [a.mastery_proc, a.haste_proc].into_iter().enumerate() {
                if let Some(b) = p {
                    sums[j + 2] += b.uptime as f64 / (10. * v[8]);
                }
            }
            sums[4] += a.white_swings as f64;
            sums[5] += a.rampages as f64;
        }
        let sec = n as f64 * v[8];
        let dps = log.total / sec;
        let err = 100. * (dps / v[10] - 1.);
        assert!(err.is_finite());
        max = max.max(err.abs());
        let diff = std::array::from_fn::<_, 6, _>(|k| sums[k] / n as f64 - v[12 + k]);
        for (x, limit) in diff.into_iter().zip([1.5, 1.5, 1., 1., 0.6, 0.2]) {
            timing = timing.max(x.abs() / limit);
        }
        let components = [0, 1, 2, 3, 6]
            .into_iter()
            .enumerate()
            .map(|(j, k)| 100. * (log.parts[k] / sec / v[18 + j] - 1.))
            .collect::<Vec<_>>();
        for x in &components {
            assert!(x.is_finite());
            parts = parts.max(x.abs());
        }
        println!("{i} dps {dps:.3} err {err:.5} timing {diff:.3?} parts {components:.3?}");
        totals.push(dps);
        ratios.push(v[10]);
    }
    assert_eq!(totals.len(), 6);
    let gains = (3..6)
        .map(|i| 100. * (totals[i] / totals[2] - ratios[i] / ratios[2]).abs())
        .sum::<f64>()
        / 3.;
    println!("max {max:.5} gain {gains:.5} timing {timing:.4} parts {parts:.4}");
    assert!(max <= 0.5 && gains <= 0.2 && timing <= 1. && parts < 2.);
}

#[test]
fn trinkets() {
    let tree = SlayerTalents::from_profile(MID1).unwrap();
    let race = ProbeRace::from_profile(MID1).unwrap();
    let mut totals = Vec::new();
    let mut ratios = Vec::new();
    let mut max = 0_f64;
    let mut parts = 0_f64;
    let mut uptime = 0_f64;
    for (i, row) in include_str!("trinkets.csv").lines().skip(1).enumerate() {
        let v: Vec<f64> = row.split(',').map(|x| x.parse().unwrap()).collect();
        let mut enchants = [Some(v[1] as u32), Some(v[2] as u32)];
        let reverse = v[3] == 1.;
        if reverse {
            enchants.reverse();
        }
        let plan = prepare(
            &tree,
            race,
            Setup {
                trinkets: v[0] as u8,
                hunt: Some(Hunt::Raid),
                glove: true,
                lining: true,
                rings: Some([7967; 2]),
                enchants,
                ..Default::default()
            },
            4,
            reverse,
            1,
            &v[4..8],
        );
        let fight = Encounter::new(vec![Phase {
            duration: (v[8] * 1000.) as u64,
            enemies: vec![1],
            moving: false,
            in_melee: true,
        }])
        .unwrap();
        let mut log = RingLog::default();
        let n = 10000;
        let mut sums = [0.; 10];
        for t in 0..n {
            let mut a = plan.start(7700784, t);
            fight.run(&mut a, &mut log).unwrap();
            if let Some(g) = a.gaze {
                sums[0] += g.window.uptime as f64 / (10. * v[8]);
                sums[1] += g.window.starts as f64;
                sums[2] += g.window.refreshes as f64;
                sums[3] += g.uptime as f64 / (10. * v[8]);
                sums[4] += g.starts as f64;
                sums[5] += g.refreshes as f64;
                sums[6] += g.stack_ms as f64 / (1000. * v[8]);
            }
            if let Some(h) = a.heart {
                sums[7] += h.0.uptime as f64 / (10. * v[8]);
                sums[8] += h.0.starts as f64;
                sums[9] += h.0.refreshes as f64;
            }
        }
        let sec = n as f64 * v[8];
        let dps = log.total / sec;
        let err = 100. * (dps / v[10] - 1.);
        assert!(err.is_finite());
        max = max.max(err.abs());
        let diff = std::array::from_fn::<_, 10, _>(|k| {
            sums[k] / n as f64 - v[[17, 18, 19, 21, 22, 23, 24, 25, 26, 27][k]]
        });
        for k in [0, 3, 7] {
            uptime = uptime.max(diff[k].abs());
        }
        let components = [0, 1, 2, 3, 6]
            .into_iter()
            .enumerate()
            .map(|(j, k)| 100. * (log.parts[k] / sec / v[12 + j] - 1.))
            .collect::<Vec<_>>();
        for x in &components {
            assert!(x.is_finite());
            parts = parts.max(x.abs());
        }
        println!("{i} dps {dps:.3} err {err:.5} timing {diff:.3?} parts {components:.3?}");
        totals.push(dps);
        ratios.push(v[10]);
    }
    assert_eq!(totals.len(), 6);
    let gains = (3..6)
        .map(|i| 100. * (totals[i] / totals[2] - ratios[i] / ratios[2]).abs())
        .sum::<f64>()
        / 3.;
    println!("max {max:.5} gain {gains:.5} uptime {uptime:.4} parts {parts:.4}");
    assert!(max <= 0.5 && gains <= 0.2 && uptime <= 1.5 && parts < 2.);
}

#[test]
fn rite() {
    let profile = include_str!("../../fury-poc/inputs/MID2.simc");
    let race = ProbeRace::from_profile(profile).unwrap();
    let text = profile
        .lines()
        .filter(|s| !s.starts_with("omnium_talents="))
        .collect::<Vec<_>>()
        .join("\n");
    let tree = SlayerTalents::from_profile(&text).unwrap();
    let mut totals = Vec::new();
    let mut ratios = Vec::new();
    let mut max = 0_f64;
    let mut parts = 0_f64;
    let mut uptime = 0_f64;
    for row in include_str!("rite.csv").lines().skip(1) {
        let v: Vec<f64> = row.split(',').map(|x| x.parse().unwrap()).collect();
        let enchants = [v[0] as u32, v[1] as u32].map(|id| (id != 0).then_some(id));
        let plan = prepare(
            &tree,
            race,
            Setup {
                jade: true,
                rings: Some([7967; 2]),
                enchants,
                ..Default::default()
            },
            4,
            false,
            0,
            &v[2..6],
        );
        let fight = Encounter::new(vec![Phase {
            duration: (v[6] * 1000.) as u64,
            enemies: vec![1],
            moving: false,
            in_melee: true,
        }])
        .unwrap();
        let mut log = RingLog::default();
        let n = 10000;
        let mut sums = [0.; 4];
        for t in 0..n {
            let mut a = plan.start(7700786, t);
            fight.run(&mut a, &mut log).unwrap();
            if let Some(r) = a.rite {
                for (u, elapsed) in sums.iter_mut().zip(r.uptime) {
                    *u += elapsed as f64 / (10. * v[6]);
                }
            }
        }
        let sec = n as f64 * v[6];
        let dps = log.total / sec;
        let err = 100. * (dps / v[8] - 1.);
        assert!(err.is_finite());
        max = max.max(err.abs());
        let diff = std::array::from_fn::<_, 4, _>(|k| sums[k] / n as f64 - v[16 + 3 * k]);
        for x in diff {
            uptime = uptime.max(x.abs());
        }
        let components =
            std::array::from_fn::<_, 4, _>(|k| 100. * (log.parts[k] / sec / v[10 + k] - 1.));
        for x in components {
            assert!(x.is_finite());
            parts = parts.max(x.abs());
        }
        println!("{enchants:?} dps {dps:.3} err {err:.5} uptime {diff:.3?} parts {components:.3?}");
        totals.push(dps);
        ratios.push(v[8]);
    }
    assert_eq!(totals.len(), 5);
    let gains = (1..5)
        .map(|i| 100. * (totals[i] / totals[0] - ratios[i] / ratios[0]).abs())
        .sum::<f64>()
        / 4.;
    println!("max {max:.5} gain {gains:.5} uptime {uptime:.4} parts {parts:.4}");
    assert!(max <= 0.5 && gains <= 0.2 && uptime <= 1. && parts < 2.);
}

#[test]
fn zuljan() {
    let profile = include_str!("../../fury-poc/inputs/MID2.simc");
    let race = ProbeRace::from_profile(profile).unwrap();
    let text = profile
        .lines()
        .filter(|s| !s.starts_with("omnium_talents="))
        .collect::<Vec<_>>()
        .join("\n");
    let tree = SlayerTalents::from_profile(&text).unwrap();
    let mut totals = Vec::new();
    let mut ratios = Vec::new();
    let mut max = 0_f64;
    let mut parts = 0_f64;
    let mut counts = 0_f64;
    for (i, row) in include_str!("zuljan.csv").lines().skip(1).enumerate() {
        let v: Vec<f64> = row.split(',').map(|x| x.parse().unwrap()).collect();
        let plan = prepare(
            &tree,
            race,
            Setup {
                jade: true,
                venom: v[0] > 0.,
                guillotine: v[1] > 0.,
                rings: Some([7967; 2]),
                enchants: [(v[3] > 0.).then_some(v[3] as u32); 2],
                ..Default::default()
            },
            4,
            v[2] > 0.,
            0,
            &v[4..8],
        );
        let fight = Encounter::new(vec![Phase {
            duration: (v[8] * 1000.) as u64,
            enemies: vec![1],
            moving: false,
            in_melee: true,
        }])
        .unwrap();
        let mut log = RingLog::default();
        let n = 10000;
        let mut sums = [0.; 3];
        for t in 0..n {
            let mut a = plan.start(7700787, t);
            fight.run(&mut a, &mut log).unwrap();
            for (x, count) in sums.iter_mut().zip(a.zuljan.unwrap().counts) {
                *x += count as f64;
            }
        }
        let sec = n as f64 * v[8];
        let dps = log.total / sec;
        let err = 100. * (dps / v[10] - 1.);
        assert!(err.is_finite());
        max = max.max(err.abs());
        let diff = std::array::from_fn::<_, 3, _>(|k| {
            sums[k] / n as f64 - [v[20] + v[21], v[22], v[23]][k]
        });
        for x in diff {
            counts = counts.max(x.abs());
        }
        let components = std::array::from_fn::<_, 8, _>(|k| {
            let amount = log.parts[[0, 1, 2, 3, 7, 8, 9, 10][k]] / sec;
            if v[12 + k] == 0. {
                assert_eq!(amount, 0.);
                0.
            } else {
                100. * (amount / v[12 + k] - 1.)
            }
        });
        for x in components {
            assert!(x.is_finite());
            parts = parts.max(x.abs());
        }
        println!("{i} dps {dps:.3} err {err:.5} counts {diff:.3?} parts {components:.3?}");
        totals.push(dps);
        ratios.push(v[10]);
    }
    assert_eq!(totals.len(), 6);
    let gains = (3..6)
        .map(|i| 100. * (totals[i] / totals[2] - ratios[i] / ratios[2]).abs())
        .sum::<f64>()
        / 3.;
    println!("max {max:.5} gain {gains:.5} counts {counts:.4} parts {parts:.4}");
    assert!(max <= 0.5 && gains <= 0.2 && counts <= 0.5 && parts < 2.);
}

#[test]
fn ulatek() {
    let profile = include_str!("../../fury-poc/inputs/MID2.simc");
    let race = ProbeRace::from_profile(profile).unwrap();
    let text = profile
        .lines()
        .filter(|s| !s.starts_with("omnium_talents="))
        .collect::<Vec<_>>()
        .join("\n");
    let tree = SlayerTalents::from_profile(&text).unwrap();
    let mut totals = Vec::new();
    let mut ratios = Vec::new();
    let mut max = 0_f64;
    let mut parts = 0_f64;
    let mut timing = 0_f64;
    for (i, row) in include_str!("ulatek.csv").lines().skip(1).enumerate() {
        let v: Vec<f64> = row.split(',').map(|x| x.parse().unwrap()).collect();
        let plan = prepare(
            &tree,
            race,
            Setup {
                jade: true,
                venom: true,
                guillotine: true,
                ulatek: true,
                rings: Some([7967; 2]),
                enchants: [(v[1] > 0.).then_some(v[1] as u32); 2],
                ..Default::default()
            },
            4,
            v[0] > 0.,
            0,
            &v[2..6],
        );
        let fight = Encounter::new(vec![Phase {
            duration: (v[6] * 1000.) as u64,
            enemies: vec![1],
            moving: false,
            in_melee: true,
        }])
        .unwrap();
        let mut log = RingLog::default();
        let n = 10000;
        let mut sums = [0.; 4];
        for t in 0..n {
            let mut a = plan.start(7700788, t);
            fight.run(&mut a, &mut log).unwrap();
            let u = a.ulatek.unwrap();
            sums[0] += u.procs as f64;
            sums[1] += u.uptime as f64 / (10. * v[6]);
            sums[2] += u.uses as f64;
            sums[3] += u.stacking as f64 / (10. * v[6]);
        }
        let sec = n as f64 * v[6];
        let dps = log.total / sec;
        let err = 100. * (dps / v[8] - 1.);
        assert!(err.is_finite());
        max = max.max(err.abs());
        let diff = std::array::from_fn::<_, 4, _>(|k| sums[k] / n as f64 - v[18 + k]);
        for (x, limit) in diff.into_iter().zip([0.5, 0.5, 0.02, 0.5]) {
            timing = timing.max(x.abs() / limit);
        }
        let components = std::array::from_fn::<_, 8, _>(|k| {
            100. * (log.parts[[0, 1, 2, 3, 8, 9, 10, 11][k]] / sec / v[10 + k] - 1.)
        });
        for x in components {
            assert!(x.is_finite());
            parts = parts.max(x.abs());
        }
        println!("{i} dps {dps:.3} err {err:.5} timing {diff:.3?} parts {components:.3?}");
        totals.push(dps);
        ratios.push(v[8]);
    }
    assert_eq!(totals.len(), 8);
    let gains = (4..7)
        .map(|i| 100. * (totals[i] / totals[3] - ratios[i] / ratios[3]).abs())
        .sum::<f64>()
        / 3.;
    println!("max {max:.5} gain {gains:.5} timing {timing:.4} parts {parts:.4}");
    assert!(max <= 0.5 && gains <= 0.2 && timing <= 1. && parts < 2.);
}

#[test]
fn native_mid2() {
    let profile = include_str!("../../fury-poc/inputs/MID2.simc");
    let race = ProbeRace::from_profile(profile).unwrap();
    let text = profile
        .lines()
        .filter(|s| !s.starts_with("omnium_talents="))
        .collect::<Vec<_>>()
        .join("\n");
    let tree = SlayerTalents::from_profile(&text).unwrap();
    let mut totals = Vec::new();
    let mut ratios = Vec::new();
    let mut max = 0_f64;
    let mut parts = 0_f64;
    let mut timing = 0_f64;
    for (i, row) in include_str!("mid2_native.csv").lines().skip(1).enumerate() {
        let v: Vec<f64> = row.split(',').map(|x| x.parse().unwrap()).collect();
        let plan = prepare(
            &tree,
            race,
            Setup {
                mid2: Some(v[0] > 0.),
                jade: true,
                venom: true,
                guillotine: true,
                ulatek: true,
                rings: Some([7967; 2]),
                enchants: [(v[2] > 0.).then_some(v[2] as u32); 2],
                ..Default::default()
            },
            4,
            v[1] > 0.,
            1,
            &v[3..7],
        );
        let fight = Encounter::new(vec![Phase {
            duration: (v[7] * 1000.) as u64,
            enemies: vec![1],
            moving: false,
            in_melee: true,
        }])
        .unwrap();
        let mut log = RingLog::default();
        let n = 10000;
        let mut sums = [0.; 5];
        for t in 0..n {
            let mut a = plan.start(7700789, t);
            fight.run(&mut a, &mut log).unwrap();
            sums[2] += a.insight().unwrap().2 as f64 / (10. * v[7]);
            let gear = a.mid2.unwrap();
            sums[0] += gear.legs.uptime as f64 / (10. * v[7]);
            sums[1] += gear.neck.uptime as f64 / (10. * v[7]);
            if let Some(r) = gear.rune {
                sums[3] += r.uptime as f64 / (10. * v[7]);
                sums[4] += r.hits as f64;
            }
        }
        let sec = n as f64 * v[7];
        let dps = log.total / sec;
        let err = 100. * (dps / v[9] - 1.);
        assert!(err.is_finite());
        max = max.max(err.abs());
        let diff = std::array::from_fn::<_, 5, _>(|k| sums[k] / n as f64 - v[21 + k]);
        for x in diff {
            timing = timing.max(x.abs());
        }
        let components = std::array::from_fn::<_, 10, _>(|k| {
            let amount = log.parts[[0, 1, 2, 3, 8, 9, 10, 11, 12, 13][k]] / sec;
            if v[11 + k] == 0. {
                assert_eq!(amount, 0.);
                0.
            } else {
                100. * (amount / v[11 + k] - 1.)
            }
        });
        for x in components {
            assert!(x.is_finite());
            parts = parts.max(x.abs());
        }
        println!("{i} dps {dps:.3} err {err:.5} timing {diff:.3?} parts {components:.3?}");
        totals.push(dps);
        ratios.push(v[9]);
    }
    assert_eq!(totals.len(), 10);
    for base in [0, 4] {
        let gains = (base + 1..base + 4)
            .map(|i| 100. * (totals[i] / totals[base] - ratios[i] / ratios[base]).abs())
            .sum::<f64>()
            / 3.;
        println!("{base} max {max:.5} gain {gains:.5} timing {timing:.4} parts {parts:.4}");
        assert!(gains <= 0.2);
    }
    assert!(max <= 0.5 && timing <= 1. && parts < 3.);
}

#[test]
fn moving_in_reach_preserves_mid2_events() {
    let profile = include_str!("../../fury-poc/inputs/MID2.simc");
    let plan = prepare(
        &SlayerTalents::with_mid2_runes(profile).unwrap(),
        ProbeRace::from_profile(profile).unwrap(),
        Setup {
            mid2: Some(true),
            jade: true,
            venom: true,
            guillotine: true,
            ulatek: true,
            rings: Some([7967; 2]),
            enchants: [Some(8689); 2],
            ..Default::default()
        },
        4,
        false,
        1,
        &[1007., 1167., 1018., 262.],
    );
    let phase = |duration, moving| Phase {
        duration,
        enemies: vec![1],
        moving,
        in_melee: true,
    };
    let stationary = Encounter::new(vec![phase(150000, false)]).unwrap();
    let mobile = Encounter::new(vec![
        phase(1, false),
        phase(999, true),
        phase(40001, false),
        phase(47239, true),
        phase(61760, false),
    ])
    .unwrap();
    #[derive(Default)]
    struct Trace(Vec<(Ms, u32, f64)>);
    impl Sink for Trace {
        fn record(&mut self, time: Ms, e: Event) {
            self.0.push((time, e.spell, e.amount));
        }
    }
    for trial in 0..128 {
        let run = |fight: &Encounter| {
            let mut trace = Trace::default();
            fight
                .run(&mut plan.start(7800000, trial), &mut trace)
                .unwrap();
            trace.0
        };
        let a = run(&stationary);
        let b = run(&mobile);
        assert_eq!(a.len(), b.len(), "trial {trial}");
        for (x, y) in a.iter().zip(b) {
            assert_eq!(x, &y, "trial {trial}");
        }
    }
    for (in_melee, enemies) in [
        (false, vec![1]),
        (true, vec![1, 2]),
        (true, vec![2]),
        (true, vec![]),
    ] {
        let unsupported = Encounter::new(vec![
            phase(10000, false),
            Phase {
                in_melee,
                enemies,
                ..phase(5000, true)
            },
        ])
        .unwrap();
        assert_eq!(
            unsupported.dps(&mut plan.start(7800000, 0)),
            Err(retail_combat::Error::Unsupported)
        );
    }
}
