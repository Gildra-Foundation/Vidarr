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
struct Trace<'a>(
    Marks<'a>,
    Vec<(Ms, u32, f64)>,
    Vec<Ms>,
    Vec<(Ms, u16)>,
    Vec<(Ms, u16)>,
);
impl Actor for Trace<'_> {
    fn step<S: Sink>(
        &mut self,
        now: Ms,
        w: &Window<'_>,
        out: &mut Output<'_, S>,
    ) -> Result<Option<Ms>, Error> {
        let cooldown = self.0.trueshot_ready_at();
        let before = self.0.spends();
        let before_stacks = self.0.bullseye_stacks();
        let next = self.0.step(now, w, out)?;
        let stars = self.0.stargazer_stacks();
        if self.4.last().map_or(0, |x| x.1) != stars {
            self.4.push((now, stars));
        }
        let stacks = self.0.bullseye_stacks();
        if stacks != 0 && stacks != before_stacks {
            self.3.push((now, stacks));
        }
        if self.0.trueshot_ready_at() != cooldown {
            self.2.push(now);
        }
        if self.0.spends() != before {
            self.1.push((now, 0, self.0.last_spend_balance()));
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
        let mut trace = Trace(plan.start(7), vec![], vec![], vec![], vec![]);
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

#[test]
fn live_auto_shot_batch() {
    let fight = Encounter::new(vec![phase(120000)]).unwrap();
    let mut scores = Vec::new();
    for row in include_str!("marks_batch.csv").lines().skip(1) {
        let v: Vec<f64> = row.split(',').map(|x| x.parse().unwrap()).collect();
        let plan = Plan::human_bow(
            v[1] as u32,
            v[2] as u32,
            Ratings::secondary(v[3..7].try_into().unwrap()),
            40.,
        )
        .unwrap();
        let mut hits = Hits::default();
        fight
            .run(&mut plan.start(7).with_auto_shot(), &mut hits)
            .unwrap();
        for (i, id) in [75, 185358, 56641].iter().enumerate() {
            assert_eq!(
                hits.0.iter().filter(|x| x.1 == *id).count() as f64,
                v[9 + i],
                "{row} spell {id}"
            );
        }
        let dps = fight.dps(&mut plan.start(7).with_auto_shot()).unwrap();
        let error = 100. * (dps / v[12] - 1.);
        println!("{} {:.4} {:.4} {:.4}%", v[7], dps, v[12], error);
        assert!(error.abs() <= 0.5 && (dps - v[12]).abs() < 4. * v[13]);
        scores.push((dps, v[12]));
    }
    assert_eq!(scores.len(), 12);
    let (a, b) = scores[0];
    let mae = scores[1..]
        .iter()
        .map(|(x, y)| 100. * (x / a - y / b).abs())
        .sum::<f64>()
        / 11.;
    let best = |f: fn(&(f64, f64)) -> f64| {
        scores
            .iter()
            .enumerate()
            .max_by(|(_, x), (_, y)| f(x).total_cmp(&f(y)))
            .unwrap()
            .0
    };
    println!(
        "MAE {mae:.5} pp, best {} vs {}",
        best(|x| x.0),
        best(|x| x.1)
    );
    assert!(mae <= 0.2);
    assert_eq!(best(|x| x.0), best(|x| x.1));
}

#[test]
fn sentinel_native() {
    use retail_formulas::marks::Sentinel;
    let fight = Encounter::new(vec![phase(120000)]).unwrap();
    let mut cases = 0;
    let mut good = true;
    for row in include_str!("sentinel.csv").lines().skip(1) {
        let (build, values) = row.split_once(',').unwrap();
        let code = match build {
            "precise" => "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIAAghBAAAAAAAAAAAA",
            "critical" => "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIgBAMMAAAAAAAAAAAAA",
            _ => panic!(),
        };
        let v: Vec<f64> = values.split(',').map(|x| x.parse().unwrap()).collect();
        let plan = Plan::sentinel_bow(
            v[1] as u32,
            v[2] as u32,
            Ratings::secondary(v[3..7].try_into().unwrap()),
            40.,
            Sentinel::decode(code).unwrap(),
        )
        .unwrap();
        let mut hits = Hits::default();
        fight.run(&mut plan.start(7), &mut hits).unwrap();
        let counts =
            [75, 185358, 56641, 19434].map(|id| hits.0.iter().filter(|x| x.1 == id).count() as f64);
        let dps = fight.dps(&mut plan.start(7)).unwrap();
        let error = 100. * (dps / v[13] - 1.);
        println!(
            "{} {:.4} {:.4} {:.4}% {:?} vs {:?}",
            v[7],
            dps,
            v[13],
            error,
            counts,
            &v[9..13]
        );
        good &= counts == v[9..13] && error.abs() <= 0.5 && (dps - v[13]).abs() < 4. * v[14];
        cases += 1;
    }
    assert_eq!(cases, 12);
    assert!(good);
    assert!(
        Sentinel::decode("C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIAAAMAAAAAAAAAAAAA")
            .is_err()
    );
}

#[test]
fn sentinel_trace() {
    let mut cases = 0;
    for line in include_str!("sentinel_trace.txt")
        .lines()
        .chain(include_str!("finish_trace.txt").lines())
        .chain(include_str!("marks_class_trace.txt").lines())
        .chain(include_str!("marks_hero_trace.txt").lines())
        .chain(include_str!("marks_stars_trace.txt").lines())
        .chain(include_str!("marks_moon_trace.txt").lines())
        .chain(include_str!("marks_storm_trace.txt").lines())
        .chain(include_str!("marks_armaments_trace.txt").lines())
        .chain(include_str!("marks_chakram_trace.txt").lines())
        .chain(include_str!("volume_trace.txt").lines())
        .chain(include_str!("vision_trace.txt").lines())
        .chain(include_str!("volley_trace.txt").lines())
        .chain(include_str!("kill_trace.txt").lines())
        .chain(include_str!("explosive_trace.txt").lines())
        .chain(include_str!("aim_trace.txt").lines())
        .chain(include_str!("quiver_trace.txt").lines())
        .chain(include_str!("fire_trace.txt").lines())
        .chain(include_str!("resets_trace.txt").lines())
        .chain(include_str!("rapid_trace.txt").lines())
        .chain(include_str!("calling_trace.txt").lines())
        .chain(include_str!("tensile_trace.txt").lines())
        .chain(include_str!("trueshot_trace.txt").lines())
        .chain(include_str!("lock_trace.txt").lines())
        .chain(include_str!("unload_trace.txt").lines())
    {
        let mut fields = line.split_whitespace();
        let code = fields.next().unwrap();
        let build = retail_formulas::marks::Sentinel::decode(code).unwrap();
        let haste = fields.next().unwrap().parse().unwrap();
        let yards = fields.next().unwrap().parse().unwrap();
        let seconds: Ms = fields.next().unwrap().parse().unwrap();
        let plan = Plan::sentinel_bow(
            135,
            608,
            Ratings::secondary([137., haste, 0., 0.]),
            yards,
            build,
        )
        .unwrap();
        let mut fields = fields.peekable();
        let outcomes: Vec<_> = if !fields.peek().unwrap().contains('/') {
            fields.next().unwrap().bytes().map(|b| b == b'1').collect()
        } else {
            vec![]
        };
        let actor = if outcomes.is_empty() {
            plan.start(7)
        } else {
            plan.start(7).replay_lock(&outcomes)
        };
        let resets: Vec<_> = if fields.peek().is_some_and(|s| s.starts_with('s')) {
            fields.next().unwrap()[1..]
                .bytes()
                .map(|b| b == b'1')
                .collect()
        } else {
            vec![]
        };
        let actor = if !resets.is_empty() {
            actor.replay_surging(&resets)
        } else {
            actor
        };
        let quiver: Vec<_> = if fields.peek().is_some_and(|s| s.starts_with('q')) {
            fields.next().unwrap()[1..]
                .bytes()
                .map(|b| b == b'1')
                .collect()
        } else {
            vec![]
        };
        let actor = if !quiver.is_empty() {
            actor.replay_quiver(&quiver)
        } else {
            actor
        };
        let event = |prefix: char| {
            fields.clone().filter_map(move |x| {
                let (time, k) = x.split_once('/')?;
                Some((time.parse::<Ms>().unwrap(), k.strip_prefix(prefix)?))
            })
        };
        let grants = event('e').map(|(t, _)| t).collect::<Vec<_>>();
        let actor = if grants.is_empty() {
            actor
        } else {
            actor.replay_marks(&grants)
        };
        let stars = event('g')
            .map(|(t, v)| (t, v.parse::<u16>().unwrap()))
            .collect::<Vec<_>>();
        let applications = event('h')
            .map(|(t, v)| (t, v.parse::<f64>().unwrap()))
            .collect::<Vec<_>>();
        let armaments = event('u')
            .map(|(t, v)| (t, v.parse::<f64>().unwrap()))
            .collect::<Vec<_>>();
        let deposits = event('d')
            .map(|(t, v)| (t, v.parse::<f64>().unwrap()))
            .collect::<Vec<_>>();
        let stacks = event('b')
            .map(|(t, v)| (t, v.parse::<u16>().unwrap()))
            .collect::<Vec<_>>();
        let residual = event('r')
            .map(|(t, v)| (t, v.parse::<f64>().unwrap()))
            .collect::<Vec<_>>();
        let actor = if deposits.is_empty() && applications.is_empty() {
            actor
        } else {
            actor.replay_residuals(&deposits, &applications)
        };
        let mut trace = Trace(actor, vec![], vec![], vec![], vec![]);
        let mut hits = Hits::default();
        Encounter::new(vec![phase(seconds * 1000)])
            .unwrap()
            .run(&mut trace, &mut hits)
            .unwrap_or_else(|e| panic!("{e:?} {code} {haste} {seconds} last {:?}", hits.0.last()));
        if fields.peek().is_some_and(|s| s.starts_with('m')) {
            let base = match code {
                "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMjhlFDDjZAmlBDAAAAAAAA8ADMA" => {
                    "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMjhlFDDDDwsMYAAAAAAAAgHYgB"
                }
                "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMjhlFDDjZwwsMYAAAAAAAAgHYgB" => {
                    "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMjhlFDDDDGmlBDAAAAAAAA8ADMA"
                }
                "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMzMssYYYMDGmlBDAAAAAAAA8ADMA" => {
                    "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMzMssYYYYwwsMYAAAAAAAAgHYgB"
                }
                _ => panic!("Missing baseline"),
            };
            let baseline = Plan::sentinel_bow(
                135,
                608,
                Ratings::secondary([137., haste, 0., 0.]),
                yards,
                retail_formulas::marks::Sentinel::decode(base).unwrap(),
            )
            .unwrap();
            let mut plain = Hits::default();
            Encounter::new(vec![phase(seconds * 1000)])
                .unwrap()
                .run(
                    &mut baseline
                        .start(7)
                        .replay_lock(&outcomes)
                        .replay_surging(&resets)
                        .replay_quiver(&quiver),
                    &mut plain,
                )
                .unwrap();
            let mut multipliers = fields.next().unwrap()[1..].bytes();
            assert_eq!(hits.0.len(), plain.0.len());
            for (&(time, spell, amount), (t, id, normal)) in hits.0.iter().zip(plain.0) {
                assert_eq!((time, spell), (t, id));
                let factor = if spell == 257045 && multipliers.next().unwrap() == b'1' {
                    1.2
                } else {
                    1.
                };
                assert!(
                    (amount - normal * factor).abs() < 1e-8,
                    "{time} {spell} {amount} {normal} {factor}"
                );
            }
            assert_eq!(multipliers.next(), None);
        }
        if line.contains("/1266081") && haste == 845. && seconds == 90 {
            // Can't Miss, Won't Miss extends the Chakram window to 17 s.
            // At 15.532 Arcane Shot still wins. Chakram fires at 16.761.
            let times = hits
                .0
                .iter()
                .filter(|x| x.1 == 1266081)
                .map(|x| x.0)
                .collect::<Vec<_>>();
            assert_eq!(times, [17227, 17867, 18507, 19147, 19787, 20427, 21067]);
        }
        if line.contains("/1253733") && haste == 1050. && seconds == 120 {
            // The marked Aimed Shot lands at 6.685 s. The fourth pulse
            // crits in Live with 1385 AP and a 37.15217% critical chance.
            let pulses = hits
                .0
                .iter()
                .filter(|x| x.1 == 1253733)
                .take(4)
                .collect::<Vec<_>>();
            assert_eq!(
                pulses.iter().map(|x| x.0).collect::<Vec<_>>(),
                [6835, 6985, 7135, 7285]
            );
            let expected = 2770. + 0.3715217 * (8030.547466 - 2770.);
            assert!(
                (pulses[3].2 - expected).abs() < 0.001,
                "Lunar Storm {} vs {expected}",
                pulses[3].2
            );
        }
        // Live 18428cd: launched at 19.981 with Trueshot (crit 0.3715217).
        // Stargazer reaches three stacks at 20.011, Trueshot ends at 20.546.
        // At 20.552 the critical hit is 22243.163195 from 9816.059548 raw.
        if grants.is_empty() && !stars.is_empty() && haste == 1050. && seconds == 120 {
            let actual = hits
                .0
                .iter()
                .find(|x| x.0 == 20552 && x.1 == 185358)
                .unwrap()
                .2;
            let expected = 9816.059548 + 0.3715217 * (22243.163195 - 9816.059548);
            assert!(
                (actual - expected).abs() < 0.001,
                "Arcane Shot crossing Trueshot: {actual} vs {expected}"
            );
        }
        for &(t, n) in &stars {
            assert_eq!(
                trace.4.iter().rev().find(|x| x.0 <= t).map(|x| x.1),
                Some(n),
                "Stargazer {t} {haste}"
            );
        }
        for &(t, n) in &trace.4 {
            let expected = stars
                .iter()
                .filter(|(at, _)| *at <= t && at + 10000 > t)
                .count();
            assert_eq!(n as usize, expected, "Stargazer {t} {haste}");
        }
        assert_eq!(trace.3, stacks, "stacks {code} {haste}");
        for (spell, reference) in [(269576, residual), (1253836, armaments)] {
            let ticks = hits.0.iter().filter(|x| x.1 == spell).collect::<Vec<_>>();
            assert_eq!(
                ticks.len(),
                reference.len(),
                "residual {spell} {code} {haste}"
            );
            for (tick, (time, value)) in ticks.into_iter().zip(reference) {
                assert_eq!(tick.0, time);
                assert!(
                    (tick.2 - value).abs() < 0.0011,
                    "{time} {tick:?} vs {value}"
                );
            }
        }
        let mut activations = vec![];
        let mut balances = vec![];
        let mut impacts = vec![];
        for item in fields {
            let (time, kind) = item.split_once('/').unwrap();
            let time = time.parse::<Ms>().unwrap();
            if kind.starts_with(['b', 'd', 'g', 'e', 'h']) {
                continue;
            }
            if kind.starts_with('u') {
                impacts.push((time, 1253836));
                continue;
            }
            if kind.starts_with('r') {
                impacts.push((time, 269576));
                continue;
            }
            if kind == "ts" {
                activations.push(time);
            } else if let Some(balance) = kind.strip_prefix('f') {
                balances.push((time, balance.parse::<f64>().unwrap()));
            } else {
                impacts.push((time, kind.parse::<u32>().unwrap()));
            }
        }
        let mut actual: Vec<_> = hits.0.iter().map(|x| (x.0, x.1)).collect();
        assert_eq!(trace.0.pending_mark_grants(), 0);
        assert_eq!(trace.2, activations, "Trueshot {haste}");
        impacts.sort_unstable();
        actual.sort_unstable();
        for (x, y) in actual.iter().zip(&impacts) {
            assert_eq!(x, y, "haste {haste}");
        }
        assert_eq!(actual.len(), impacts.len());
        assert_eq!(trace.1.len(), balances.len());
        for ((t, _, balance), (expected, focus)) in trace.1.iter().zip(balances) {
            assert_eq!(*t, expected);
            assert!(
                (balance - focus).abs() < 1e-8,
                "haste {haste} at {t}: {balance} vs {focus}"
            );
        }
        cases += 1;
    }
    assert_eq!(cases, 312);
}

// Keep independent sample files as separate tests. This lets cargo run
// groups concurrently and makes each group independently reproducible.
macro_rules! channel_controls {
    ($name:ident,$csv:literal,$cases:literal,$trials:literal) => {
        #[test]
        fn $name() {
            check_channels(include_str!($csv), $cases, $trials);
        }
    };
}
channel_controls!(rapid_fire_default_latency_rapid, "rapid.csv", 12, 5000);
channel_controls!(rapid_fire_default_latency_finish, "finish.csv", 18, 20000);
channel_controls!(rapid_fire_default_latency_volume, "volume.csv", 30, 20000);
channel_controls!(rapid_fire_default_latency_vision, "vision.csv", 18, 20000);
channel_controls!(rapid_fire_default_latency_volley, "volley.csv", 12, 20000);
channel_controls!(rapid_fire_default_latency_kill, "kill.csv", 12, 20000);
channel_controls!(
    rapid_fire_default_latency_explosive,
    "explosive.csv",
    18,
    20000
);
channel_controls!(rapid_fire_default_latency_aim, "aim.csv", 30, 20000);
channel_controls!(rapid_fire_default_latency_quiver, "quiver.csv", 12, 20000);
channel_controls!(rapid_fire_default_latency_fire, "fire.csv", 12, 20000);
channel_controls!(rapid_fire_default_latency_resets, "resets.csv", 18, 5000);
channel_controls!(
    rapid_fire_default_latency_passives,
    "passives.csv",
    36,
    5000
);
channel_controls!(rapid_fire_default_latency_calling, "calling.csv", 6, 5000);
channel_controls!(rapid_fire_default_latency_tensile, "tensile.csv", 6, 5000);
channel_controls!(rapid_fire_default_latency_trueshot, "trueshot.csv", 6, 5000);
channel_controls!(rapid_fire_default_latency_lock, "lock.csv", 6, 5000);
channel_controls!(rapid_fire_default_latency_unload, "unload.csv", 18, 5000);

fn check_channels(csv: &str, cases: usize, n: u64) {
    use retail_combat::trials::estimate;
    use retail_formulas::marks::Sentinel;
    let fight = Encounter::new(vec![phase(120000)]).unwrap();
    let mut good = true;
    let mut lines = csv.lines();
    let header = lines.next().unwrap();
    let names: Vec<_> = header.split(',').skip(1).collect();
    assert_eq!(lines.clone().count(), cases);
    for row in lines {
        let (build, values) = row.split_once(',').unwrap();
        let code = match build {
            "no_scope" => "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIgBMghBAAAAAAAAAA8ADA",
            "unload" => "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIgBMghBYAAAAAAAAAgHAA",
            "obsidian" => "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMMssYYYYAGwAAAAAAAAAPwAA",
            "eagle" => "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMMswwwwAMgBAAAAAAAAegBG",
            "avian" => "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMMswwwwAMLwAAAAAAAAAPwAA",
            "unmatched1" => {
                "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMPghFGGGGgBMAAAAAAAAwDMA"
            }
            "unmatched2" => "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMjhFGGGGgBMAAAAAAAAwDMA",
            "focused" => "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMjhlFDDDDGmFYAAAAAAAAgHYgB",
            "surging" => "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMjhlFDDDDwsMYAAAAAAAAgHYgB",
            "small1" => {
                "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMYstMzMjZegZAmlBDAAAgBAAAgZ2mxA"
            }
            "small2" => {
                "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMYstMzMjZmZAmlBDAAAgBAAAgZ2mxA"
            }
            "bullseye" => {
                "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMYstMzMjZmZmZBzygZAAAAGAAAAmZbGD"
            }
            "master" => {
                "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMYstMzMzMzMzYBzygZAAAAGAAAAmZbGD"
            }
            "both_procs" => {
                "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMYstMzMzMzMzMLYWGMDAAAwAAAAwMbzYA"
            }
            "volume" => {
                "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMYstMzMjZmZAmlBzAAAAMAAAAMz2MG"
            }
            "frenzy" => {
                "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMYstMzMjZmZGwsMYGAAAgBAAAgZ2mxA"
            }
            "tenacious" => {
                "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMYstMzMjZmZGLYWGMDAAAwAAAAwMbzYA"
            }
            "vision" => {
                "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMYstMDjZMDwsMYAAAAMAAAAMz2MG"
            }
            "bullet" => {
                "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMYstMzYMjZAmlBDAAAgBAAAgZ2mxA"
            }
            "pierce" => {
                "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMYstMzMjZMDwsMYAAAAMAAAAMz2MG"
            }
            "volley" => "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMYYxwYGzAMLDGAAAADAAAAzsNjB",
            "salvo" => "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMYYZGGzYGgZZwAAAAYAAAAYmtZMA",
            "kill" => "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMALGGGzAMLDGAAAADAAAAzsNjB",
            "quick" => "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMALGGzYGgZZwAAAAYAAAAYmtZMA",
            "explosive" => "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMALGGGzAMLDGAAAAAAAAYGGD",
            "detonation" => {
                "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMALGGGzAMLDGAAAAAAAAYGzYA"
            }
            "unstable" => {
                "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMALGGGzAMLDGAAAAAAAAYmtZMA"
            }
            "aim2a" => "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMjhlFDDjZAmlBDAAAAAAAAcBDMA",
            "aim2b" => "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMjhlFDDjZAmlBDAAAAAAAA8BDMA",
            "aim3" => "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMjhlFDDjZAmlBDAAAAAAAAMDMA",
            "aim_mid" => "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMALGGGzAMLDGAAAAAAAAYGYA",
            "aim_base" => "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMALGGGzAMGMAAAAAAAAwMwA",
            "quiver" => "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMzMssYYYYwwsMYAAAAAAAAgHYgB",
            "quiver_fire" => {
                "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMzMssYYYMDGmlBDAAAAAAAA8ADMA"
            }
            "fire" => "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMjhlFDDjZAmlBDAAAAAAAA8ADMA",
            "fire_aim" => {
                "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMjhlFDDjZwwsMYAAAAAAAAgHYgB"
            }
            "resets" => "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMjhlFDDDDGmlBDAAAAAAAA8ADMA",
            "passives" => {
                "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMjhlFDDDDwsADAAAAAAAA8ADMA"
            }
            "calling" => "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMMswwwwAMgBAAAAAAAAegBA",
            "tensile" => "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMMghhhBYADAAAAAAAA8ADA",
            "trueshot" => "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMMgBMMADYAAAAAAAAgHYAA",
            "lock" => "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIgBMghBYADAAAAAAAA8ADA",
            "both" => "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIgBMghBYAAAAAAAAAgHYAA",
            "rapid" => "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIgBMghBAAAAAAAAAAAA",
            "take_aim" => "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIgBMghBAAAAAAAAAA8AAA",
            _ => panic!(),
        };
        let v: Vec<f64> = values.split(',').map(|x| x.parse().unwrap()).collect();
        assert_eq!(v.len(), names.len());
        let field = |name: &str| names.iter().position(|&s| s == name).map(|i| v[i]);
        let required = |name: &str| field(name).unwrap_or_else(|| panic!("missing {name}"));
        let plan = Plan::sentinel_bow(
            required("agility") as u32,
            required("weapon_sum") as u32,
            Ratings::secondary(["crit", "haste", "mastery", "versatility"].map(required)),
            40.,
            Sentinel::decode(code).unwrap(),
        )
        .unwrap();
        let expected = [
            required("auto"),
            required("arcane") + field("unload").unwrap_or(0.),
            required("steady"),
            required("aimed"),
            required("rapid"),
            field("explosive").unwrap_or(0.),
            field("kill").unwrap_or(0.) + field("kill_unload").unwrap_or(0.),
            field("volley").unwrap_or(0.),
        ];
        let mut hits = Hits::default();
        let mut counts = [0.; 8];
        let mut bleed = retail_combat::trials::Accumulator::default();
        let mut bleed_count = retail_combat::trials::Accumulator::default();
        let mut ticks = retail_combat::trials::Accumulator::default();
        assert_eq!(required("n"), n as f64);
        let result = estimate(n, |trial| {
            hits.0.clear();
            fight.run(
                &mut plan.start(7).with_channel_lag(80500000, trial),
                &mut hits,
            )?;
            let mut damage = 0.;
            let previous = counts[4];
            let mut residual = 0.;
            let mut nticks = 0.;
            for &(_, id, amount) in &hits.0 {
                if id == 269576 {
                    residual += amount;
                    nticks += 1.;
                    damage += amount;
                    continue;
                }
                counts[match id {
                    75 => 0,
                    185358 => 1,
                    56641 => 2,
                    19434 => 3,
                    257045 => 4,
                    212431 => 5,
                    53351 => 6,
                    260247 => 7,
                    _ => panic!(),
                }] += 1.;
                damage += amount;
            }
            bleed.push(residual / 120.)?;
            bleed_count.push(nticks)?;
            ticks.push(counts[4] - previous)?;
            Ok(damage / 120.)
        })
        .unwrap();
        let dps = required("dps");
        if let Some(expected) = field("bleed_dps") {
            let (damage, count) = (bleed.finish().unwrap(), bleed_count.finish().unwrap());
            println!(
                "bleed {} {:.4} vs {:.4} ticks {:.4} vs {:.4}",
                required("seed"),
                damage.mean,
                expected,
                count.mean,
                required("bleed")
            );
            good &= (damage.mean - expected).abs() <= 0.01 * expected
                && (count.mean - required("bleed")).abs()
                    <= 4. * std::f64::consts::SQRT_2 * count.se;
        }
        let error = 100. * (result.mean / dps - 1.);
        let delta: Vec<_> = counts
            .iter()
            .zip(expected)
            .map(|(x, y)| x / n as f64 - y)
            .collect();
        println!(
            "{} {:.4} {:.4} {:.4}% deltas {:.4?}",
            required("seed"),
            result.mean,
            dps,
            error,
            delta
        );
        // A reset adds up to ten correlated ticks. SimC exports only
        // their mean. Under equal distributions, two independent equal-size
        // samples have a difference SE of sqrt(2) times the model SE.
        let tick_limit = if n == 20000 || matches!(build, "surging" | "resets") {
            4. * std::f64::consts::SQRT_2 * ticks.finish().unwrap().se
        } else {
            0.10
        };
        good &= delta[..4].iter().all(|x| x.abs() < 0.10)
            && delta[4].abs() < tick_limit
            && delta[5..].iter().all(|x| x.abs() < 0.1)
            && error.abs() <= 0.5
            && (result.mean - dps).abs() < 4. * result.se.hypot(required("se"));
    }
    assert!(good);
}

#[test]
fn shared_trajectories_preserve_single_candidate_results() {
    use retail_combat::trials::estimate;
    use retail_formulas::marks::{batch, Sentinel};
    let fight = Encounter::new(vec![phase(123456)]).unwrap();
    let rapid =
        Sentinel::decode("C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIgBMghBAAAAAAAAAAAA")
            .unwrap();
    let take =
        Sentinel::decode("C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIgBMghBAAAAAAAAAA8AAA")
            .unwrap();
    let both =
        Sentinel::decode("C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIgBMghBYAAAAAAAAAgHYAA")
            .unwrap();
    let lock =
        Sentinel::decode("C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIgBMghBYADAAAAAAAA8ADA")
            .unwrap();
    let ts =
        Sentinel::decode("C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMMgBMMADYAAAAAAAAgHYAA")
            .unwrap();
    let tensile =
        Sentinel::decode("C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMMghhhBYADAAAAAAAA8ADA")
            .unwrap();
    let calling =
        Sentinel::decode("C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMMswwwwAMgBAAAAAAAAegBA")
            .unwrap();
    let passives = Sentinel::decode(
        "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMjhlFDDDDwsADAAAAAAAA8ADMA",
    )
    .unwrap();
    let resets = Sentinel::decode(
        "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMjhlFDDDDGmlBDAAAAAAAA8ADMA",
    )
    .unwrap();
    let fire = Sentinel::decode(
        "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMjhlFDDjZwwsMYAAAAAAAAgHYgB",
    )
    .unwrap();
    let quiver = Sentinel::decode(
        "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMzMssYYYMDGmlBDAAAAAAAA8ADMA",
    )
    .unwrap();
    let aim =
        Sentinel::decode("C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMALGGGzAMLDGAAAAAAAAYGYA")
            .unwrap();
    let unstable = Sentinel::decode(
        "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMALGGGzAMLDGAAAAAAAAYmtZMA",
    )
    .unwrap();
    let kill = Sentinel::decode(
        "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMALGGGzAMLDGAAAADAAAAzsNjB",
    )
    .unwrap();
    let quick = Sentinel::decode(
        "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMALGGzYGgZZwAAAAYAAAAYmtZMA",
    )
    .unwrap();
    let volley = Sentinel::decode(
        "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMYYxwYGzAMLDGAAAADAAAAzsNjB",
    )
    .unwrap();
    let salvo = Sentinel::decode(
        "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMYYZGGzYGgZZwAAAAYAAAAYmtZMA",
    )
    .unwrap();
    let vision = Sentinel::decode(
        "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMYstMDjZMDwsMYAAAAMAAAAMz2MG",
    )
    .unwrap();
    let bullet = Sentinel::decode(
        "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMYstMzYMjZAmlBDAAAgBAAAgZ2mxA",
    )
    .unwrap();
    let pierce = Sentinel::decode(
        "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMYstMzMjZMDwsMYAAAAMAAAAMz2MG",
    )
    .unwrap();
    let frenzy = Sentinel::decode(
        "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMYstMzMjZmZGwsMYGAAAgBAAAgZ2mxA",
    )
    .unwrap();
    let bullseye = Sentinel::decode(
        "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMYstMzMjZmZmZBzygZAAAAGAAAAmZbGD",
    )
    .unwrap();
    let master = Sentinel::decode(
        "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMYstMzMzMzMzYBzygZAAAAGAAAAmZbGD",
    )
    .unwrap();
    let both_procs = Sentinel::decode(
        "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMYstMzMzMzMzMLYWGMDAAAwAAAAwMbzYA",
    )
    .unwrap();
    let class = Sentinel::decode(
        include_str!("marks_class_trace.txt")
            .split_whitespace()
            .next()
            .unwrap(),
    )
    .unwrap();
    let hero = Sentinel::decode(
        include_str!("marks_hero.csv")
            .lines()
            .find(|row| row.starts_with("hero_seven,"))
            .unwrap()
            .split(',')
            .nth(2)
            .unwrap(),
    )
    .unwrap();
    let stars = Sentinel::decode(
        include_str!("marks_stars_trace.txt")
            .split_whitespace()
            .next()
            .unwrap(),
    )
    .unwrap();
    let moon = Sentinel::decode(
        include_str!("marks_moon_trace.txt")
            .split_whitespace()
            .next()
            .unwrap(),
    )
    .unwrap();
    let storm = Sentinel::decode(
        include_str!("marks_storm_trace.txt")
            .split_whitespace()
            .next()
            .unwrap(),
    )
    .unwrap();
    let arms = Sentinel::decode(
        include_str!("marks_armaments_trace.txt")
            .split_whitespace()
            .next()
            .unwrap(),
    )
    .unwrap();
    let chakra = |i| {
        Sentinel::decode(
            include_str!("marks_chakram_trace.txt")
                .lines()
                .nth(i)
                .unwrap()
                .split_whitespace()
                .next()
                .unwrap(),
        )
        .unwrap()
    };
    let runes = Sentinel::from_simc_profile(&format!(
        "talents={}\nomnium_talents=136822:1/136819:1/136817:1/136818:1/136814:1",
        include_str!("marks_omnium.csv")
            .lines()
            .nth(1)
            .unwrap()
            .split(',')
            .next()
            .unwrap()
    ))
    .unwrap();
    let inputs = [
        (runes, 40., 930., 420),
        (runes, 40., 930., 260),
        (runes, 40., 930., 420),
        (chakra(0), 40., 930., 420),
        (chakra(0), 40., 930., 260),
        (chakra(6), 40., 930., 420),
        (chakra(6), 40., 930., 260),
        (arms, 40., 930., 420),
        (arms, 40., 930., 260),
        (storm, 40., 930., 420),
        (storm, 40., 930., 260),
        (moon, 40., 930., 420),
        (moon, 40., 930., 260),
        (stars, 40., 930., 420),
        (stars, 40., 930., 260),
        (hero, 40., 930., 420),
        (hero, 40., 930., 260),
        (class, 40., 930., 420),
        (class, 40., 930., 260),
        (master, 40., 930., 420),
        (master, 40., 930., 260),
        (bullseye, 40., 930., 420),
        (bullseye, 40., 930., 260),
        (both_procs, 40., 930., 420),
        (both_procs, 40., 930., 260),
        (frenzy, 40., 930., 420),
        (frenzy, 40., 930., 260),
        (vision, 40., 930., 420),
        (vision, 40., 930., 260),
        (bullet, 40., 930., 420),
        (bullet, 40., 930., 260),
        (pierce, 40., 930., 420),
        (pierce, 40., 930., 260),
        (volley, 40., 930., 420),
        (volley, 40., 930., 260),
        (salvo, 40., 930., 420),
        (salvo, 40., 930., 260),
        (kill, 40., 930., 420),
        (kill, 40., 930., 260),
        (quick, 40., 930., 420),
        (quick, 40., 930., 260),
        (unstable, 40., 930., 420),
        (unstable, 40., 930., 260),
        (aim, 40., 930., 420),
        (aim, 40., 930., 260),
        (quiver, 40., 930., 420),
        (quiver, 40., 930., 260),
        (fire, 40., 930., 420),
        (fire, 40., 930., 260),
        (resets, 40., 930., 420),
        (resets, 40., 930., 260),
        (passives, 40., 930., 420),
        (passives, 40., 930., 260),
        (calling, 40., 930., 420),
        (calling, 40., 930., 260),
        (tensile, 40., 930., 420),
        (tensile, 40., 930., 260),
        (ts, 40., 930., 420),
        (ts, 40., 930., 260),
        (lock, 40., 930., 420),
        (lock, 40., 930., 260),
        (both, 40., 930., 420),
        (both, 40., 930., 260),
        (rapid, 40., 930., 420),
        (take, 40., 930., 420),
        (rapid, 20., 930., 420),
        (rapid, 40., 930., 260),
        (take, 40., 930., 260),
        (take, 40., 680., 300),
    ];
    let plans = || {
        inputs
            .iter()
            .enumerate()
            .map(|(i, &(build, distance, haste, crit))| {
                Plan::sentinel_bow(
                    120 + crit / 30,
                    560 + crit / 10,
                    Ratings::secondary([
                        crit as f64,
                        haste,
                        if i == 2 { 1050. } else { 680. },
                        if i == 2 { 450. } else { 200. },
                    ]),
                    distance,
                    build,
                )
                .unwrap()
            })
            .collect::<Vec<_>>()
    };
    for seed in [42, 73] {
        let expected = plans()
            .iter()
            .map(|plan| {
                estimate(100, |trial| {
                    fight.dps(&mut plan.start(7).with_channel_lag(seed, trial))
                })
                .unwrap()
            })
            .collect::<Vec<_>>();
        for workers in [1, 4] {
            let mut candidates = plans();
            candidates.reverse();
            let mut scores =
                batch::score(&fight, candidates, workers.try_into().unwrap(), 100, seed).unwrap();
            scores.reverse();
            assert_eq!(scores, expected);
        }
    }
    let control = Plan::human_bow(120, 500, Ratings::default(), 40.).unwrap();
    assert_eq!(
        batch::score(&fight, vec![control], 1.try_into().unwrap(), 100, 42),
        Err(Error::Unsupported)
    );
}

#[test]
fn explosive_refresh_on_either_side_of_first_tick() {
    // Live 18428cd, 298 bow, no channel latency. The second projectile
    // refreshes at 1.539 or 1.227. Trueshot affects ticks dynamically.
    let build = retail_formulas::marks::Sentinel::decode(
        "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMALGGGzAMLDGAAAAAAAAYmtZMA",
    )
    .unwrap();
    for (haste, trueshot, weights) in [
        (1050., 2412, vec![1., 1.4, 1.4, 1.4, 1.4, 1.4]),
        (3600., 1788, vec![1.6; 5]),
    ] {
        let ratings = Ratings::secondary([137., haste, 0., 0.]);
        let crit = 0.1 + ratings.human().unwrap().crit;
        let plan = Plan::sentinel_bow(135, 608, ratings, 40., build).unwrap();
        let mut hits = Hits::default();
        let mut trace = Trace(plan.start(7), vec![], vec![], vec![], vec![]);
        Encounter::new(vec![phase(7000)])
            .unwrap()
            .run(&mut trace, &mut hits)
            .unwrap();
        assert_eq!(trace.2, vec![trueshot]);
        let ticks: Vec<_> = hits.0.into_iter().filter(|x| x.1 == 212431).collect();
        assert_eq!(ticks.len(), weights.len());
        for (i, ((time, _, amount), weight)) in ticks.into_iter().zip(weights).enumerate() {
            assert_eq!(time, 1333 + i as Ms * 1000);
            let extra = if time < trueshot {
                crit * 1.10
            } else {
                (crit + 0.1) * 1.32
            };
            let expected = 4932.247755 * weight * (1. + extra);
            assert!(
                (amount - expected).abs() < 0.00001,
                "{haste} {time}: {amount} vs {expected}"
            );
        }
    }
}

#[test]
fn salvo_refresh_and_volley_pulses_use_live_crit_buffs() {
    // At 40 yards Salvo's missile lands at 3245 ms. Four pending
    // 1.4x ticks plus four new ticks are spread over five ticks.
    let code = "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMYYZGGzYGgZZwAAAAYAAAAYmtZMA";
    let build = retail_formulas::marks::Sentinel::decode(code).unwrap();
    let ratings = Ratings::secondary([137., 1050., 0., 0.]);
    let crit = 0.1 + ratings.human().unwrap().crit;
    let plan = Plan::sentinel_bow(135, 608, ratings, 40., build).unwrap();
    let mut hits = Hits::default();
    let mut trace = Trace(plan.start(7), vec![], vec![], vec![], vec![]);
    Encounter::new(vec![phase(9000)])
        .unwrap()
        .run(&mut trace, &mut hits)
        .unwrap();
    assert_eq!(trace.2, vec![3618]);
    for (spell, first, interval, base, weights) in [
        (260247, 2912, 500, 1889.356143, vec![1.; 12]),
        (
            212431,
            1333,
            1000,
            4932.247755,
            vec![1., 1.4, 1.92, 1.92, 1.92, 1.92, 1.92],
        ),
    ] {
        let ticks: Vec<_> = hits.0.iter().filter(|x| x.1 == spell).collect();
        assert_eq!(ticks.len(), weights.len());
        for (i, (&(time, _, amount), weight)) in ticks.into_iter().zip(weights).enumerate() {
            assert_eq!(time, first + i as Ms * interval);
            let extra = if time < 3618 {
                crit * 1.10
            } else {
                (crit + 0.1) * 1.32
            };
            let expected = base * weight * (1. + extra);
            assert!(
                (amount - expected).abs() < 0.00001,
                "{spell} {time}: {amount} vs {expected}"
            );
        }
    }
}

#[test]
fn vision_crit_order_and_single_use_bulletstorm() {
    let ratings = Ratings::secondary([137., 1050., 0., 0.]);
    let crit = 0.1 + ratings.human().unwrap().crit;
    let mut baseline = vec![];
    for (i, code) in [
        "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMYstMDjZMDwsMYAAAAMAAAAMz2MG",
        "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMYstMzYMjZAmlBDAAAgBAAAgZ2mxA",
        "C4PAAAAAAAAAAAAAAAAAAAAAAAAACABsBAAAAAAAAAAAAIMYstMzMjZMDwsMYAAAAMAAAAMz2MG",
    ]
    .iter()
    .enumerate()
    {
        let build = retail_formulas::marks::Sentinel::decode(code).unwrap();
        let plan = Plan::sentinel_bow(135, 608, ratings, 40., build).unwrap();
        let mut hits = Hits::default();
        let mut trace = Trace(plan.start(7), vec![], vec![], vec![], vec![]);
        Encounter::new(vec![phase(20000)])
            .unwrap()
            .run(&mut trace, &mut hits)
            .unwrap();
        assert_eq!(trace.2, vec![3618]);
        // SimC 18428cd, volley_damage, at 3.412 s and 3.912 s.
        for (t, extra, chance) in [
            (3412, if i == 2 { 1.171739 } else { 1.10 }, crit),
            (3912, if i == 2 { 1.794435 } else { 1.54 }, crit + 0.2),
        ] {
            let amount = hits.0.iter().find(|x| x.0 == t && x.1 == 260247).unwrap().2;
            assert!((amount - 1889.356143 * (1. + chance * extra)).abs() < 0.001);
        }
        let aimed: Vec<_> = hits
            .0
            .iter()
            .filter(|x| x.1 == 19434)
            .take(3)
            .map(|x| x.2)
            .collect();
        assert_eq!(aimed.len(), 3);
        if i == 0 {
            baseline = aimed;
        } else if i == 1 {
            for ((before, after), ratio) in baseline.iter().zip(aimed).zip([1., 1.2, 1.]) {
                assert!((after / before - ratio).abs() < 1e-10);
            }
        }
    }
}

#[test]
fn volley_ranks_second_bullet_and_forced_mark() {
    // All five profiles share the same shot clock. Compare expected damage
    // with an identical random stream, including Aimed Shot mark consumption.
    let mut builds = include_str!("volume_trace.txt")
        .lines()
        .step_by(6)
        .map(|row| {
            let code = row.split_whitespace().next().unwrap();
            let build = retail_formulas::marks::Sentinel::decode(code).unwrap();
            let plan = Plan::sentinel_bow(
                135,
                608,
                Ratings::secondary([137., 1050., 0., 0.]),
                40.,
                build,
            )
            .unwrap();
            let mut hits = Hits::default();
            Encounter::new(vec![phase(20000)])
                .unwrap()
                .run(&mut plan.start(7), &mut hits)
                .unwrap();
            hits.0
        });
    let [one, two, volume, frenzy, tenacious]: [_; 5] =
        std::array::from_fn(|_| builds.next().unwrap());
    assert_eq!(frenzy, tenacious);
    let mut aimed = vec![];
    let mut first_rapid = None;
    for i in 0..one.len() {
        let (t, spell, base) = one[i];
        let ratio = match spell {
            260247 => 1.24 / 1.12,
            212431 => 1.16 / 1.08,
            _ => 1.,
        };
        assert_eq!((t, spell), (two[i].0, two[i].1));
        assert!((two[i].2 / base - ratio).abs() < 1e-10);
        if spell == 19434 {
            aimed.push(volume[i].2 / two[i].2);
        }
        if spell == 257045 && first_rapid.is_none() {
            first_rapid = Some(frenzy[i].2 / volume[i].2);
        }
    }
    assert_eq!(&aimed[..2], &[1., 1.]);
    assert!((aimed[2] - 1.2).abs() < 1e-10);
    // 40% bonus guaranteed instead of a 30% roll at the channel start.
    assert!((first_rapid.unwrap() - 1.4 / 1.12).abs() < 1e-10);
}

#[test]
fn stock_sentinel_matches_controlled_build() {
    use retail_formulas::marks::Sentinel;
    let stock = Sentinel::from_simc_profile(include_str!("marks_mid2_stock.simc")).unwrap();
    let control = Sentinel::from_simc_profile("talents=C4PAAAAAAAAAAAAAAAAAAAAAAwCMwMGNWGQmBbAAAAAAAAgZMjZWMjZmxMYMNjBjtlZmZmZmZmZhZWGMDAAYMzMGAzYbDGgNmZbGD\nomnium_talents=136822:1/136819:1/136817:1/136818:1/136814:1").unwrap();
    assert_eq!(stock, control);
}
