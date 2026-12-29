// Appended to the existing allocation meter by measure.py.
use retail_formulas::{
    fury::rotation::hybrid::{Equipment, GearCheck, GearScreen},
    selection::partition,
};
use std::{collections::BTreeSet, io::Write};

const MAX_HEAP: usize = 32 * 1024 * 1024;
const OFFSETS: [usize; 5] = [0, 1, 4, 9, 11];

// Every nonzero difference between these offsets is unique mod 32.
// A shift gives the next market with no repeated pair of alternatives.
fn directory(m: usize) -> [usize; 6] {
    let mut ids = [0; 6];
    for (i, offset) in OFFSETS.iter().enumerate() {
        ids[i + 1] = (m + offset) % 32 + 1;
    }
    ids
}

fn persist(
    file: &mut fs::File,
    checks: &[GearCheck<'_>],
    picks: &[usize],
    groups: &[usize; 32],
    seed: u64,
    tied: bool,
) -> (usize, usize, usize) {
    assert_eq!(checks.len(), 32);
    let mut ratios = BTreeSet::new();
    let mut deltas = BTreeSet::new();
    let mut positive = 0;
    for (m, check) in checks.iter().enumerate() {
        let groups = groups[m];
        let ids = directory(m);
        let rows = check.ranking();
        assert_eq!(
            (rows.len(), check.groups(), check.seed()),
            (6, groups, seed)
        );
        let leader = rows[0];
        let mut seen = [false; 6];
        let mut close = false;
        for row in rows {
            let i = row.standing.index;
            assert!(!std::mem::replace(&mut seen[i], true));
            assert!(row.score.dps.is_finite() && row.score.dps > 0.);
            let (pick, gain) = row.against_pick.unwrap();
            assert_eq!(pick, picks[m]);
            assert!(gain.percent.is_finite() && gain.standard_error_pp.is_finite());
            ratios.insert((ids[pick], ids[i]));
            for &j in &ids {
                if j < ids[i] {
                    deltas.insert((j, ids[i]));
                }
            }
            let gap = row.against_leader.unwrap();
            assert_eq!(gap.leader, leader.standing.index);
            assert_eq!(gap.delta_dps, row.score.dps - leader.score.dps);
            assert!(gap.standard_error.is_finite() && gap.standard_error >= 0.);
            if i == gap.leader || tied {
                assert_eq!((gap.delta_dps, gap.standard_error), (0., 0.));
            }
            if i != gap.leader {
                close |= gap.delta_dps + 3.2 * gap.standard_error >= 0.;
                positive += usize::from(gap.standard_error > 0.);
            }
            let s = row.standing;
            let g = row.score.gain;
            let bits = [
                s.paired_dps,
                s.gain_pct,
                s.standard_error_pp,
                row.score.dps,
                row.score.standard_error,
                g.percent,
                g.standard_error_pp,
                g.unpaired_error_pp,
                gain.percent,
                gain.standard_error_pp,
                gain.unpaired_error_pp,
                gap.delta_dps,
                gap.standard_error,
            ]
            .map(|x| {
                assert!(x.is_finite());
                x.to_bits()
            });
            writeln!(
                file,
                "{groups} {seed} {m} {i} {pick} {} {} {bits:?}",
                gap.leader, s.contender
            )
            .unwrap();
        }
        assert_eq!(check.directly_close(3.2).unwrap(), close);
    }
    file.flush().unwrap();
    assert_eq!(deltas.len(), 352);
    if tied {
        assert_eq!((ratios.len(), positive), (192, 0));
    } else {
        assert!(positive > 0);
    }
    (ratios.len(), deltas.len(), positive)
}

const PILOT: usize = 64;
const SHORT: usize = 2 * PILOT;
const LONG: usize = 4 * PILOT;

fn split<'a>(
    checks: Vec<GearCheck<'a>>,
    groups: &[usize; 32],
    workers: usize,
) -> (Vec<GearCheck<'a>>, [usize; 2]) {
    let (a, b): (Vec<_>, Vec<_>) = checks
        .into_iter()
        .enumerate()
        .partition(|(i, _)| groups[*i] == SHORT);
    let mut ranked = Vec::with_capacity(groups.len());
    let mut counts = [0; 2];
    for (j, lists) in [a, b].into_iter().enumerate() {
        let (indices, inputs): (Vec<_>, Vec<_>) = lists.into_iter().unzip();
        let (out, n) = GearCheck::confirm_many(inputs, [SHORT, LONG][j], workers).unwrap();
        counts[j] = n;
        ranked.extend(indices.into_iter().zip(out));
    }
    ranked.sort_unstable_by_key(|r| r.0);
    (ranked.into_iter().map(|(_, c)| c).collect(), counts)
}

// Linux x86_64. Measure CPU over the whole process including worker threads.
fn cpu_ns() -> u64 {
    #[repr(C)]
    struct Timespec {
        sec: i64,
        nsec: i64,
    }
    extern "C" {
        fn clock_gettime(id: i32, t: *mut Timespec) -> i32;
    }
    let mut t = Timespec { sec: 0, nsec: 0 };
    // SAFETY: the target has a Linux timespec ABI and t is writable.
    assert_eq!(unsafe { clock_gettime(2, &mut t) }, 0);
    (t.sec * 1_000_000_000 + t.nsec) as u64
}

fn main() {
    let a: Vec<_> = std::env::args().skip(1).collect();
    let actor = match a[0].as_str() {
        "Elkardia" => Control::Elkardia,
        "MID1" => Control::Mid1,
        "MID2" => Control::Mid2,
        _ => panic!(),
    };
    let workers: usize = a[1].parse().unwrap();
    let tied = match a[2].as_str() {
        "tied" => true,
        "varied" => false,
        _ => panic!(),
    };
    let text = fs::read_to_string(&a[3]).unwrap();
    let profile = actor.load_static(&text).unwrap();
    assert_eq!(
        profile.excluded_omnium().len(),
        if actor == Control::Mid2 { 5 } else { 0 }
    );
    let base = profile.candidate();
    let mut file = fs::File::create_new(&a[4]).unwrap();
    let groups = std::array::from_fn(|m| match a[5].as_str() {
        "alternating" => {
            if m % 2 == 0 {
                SHORT
            } else {
                LONG
            }
        }
        "halves" => {
            if m < 16 {
                SHORT
            } else {
                LONG
            }
        }
        _ => panic!(),
    });
    let models = [SHORT, LONG].map(|n| {
        (0..32)
            .filter(|&m| groups[m] == n)
            .flat_map(directory)
            .collect::<BTreeSet<_>>()
    });
    let [short, long] = models.each_ref().map(|s| s.len());
    let union = models[0].union(&models[1]).count();
    assert_eq!(union, 33);
    let start = begin();
    let options: Vec<_> = (0..32)
        .map(|m| {
            let ids = directory(m);
            std::array::from_fn::<_, 5, _>(|i| {
                let id = ids[i + 1] as f64;
                let mut stats = base.items[0];
                if tied {
                    // Preserve total armor while keeping both key columns distinct.
                    stats.armor -= id;
                    stats.bonus_armor += id;
                } else {
                    stats.strength += id;
                    stats.ratings[1] += 3. * id;
                    stats.ratings[3] += id % 4.;
                }
                [stats]
            })
        })
        .collect();
    let keys = options
        .iter()
        .map(|one| {
            one.iter()
                .map(|[s]| {
                    let [c, h, m, v] = s.ratings;
                    [s.strength, s.armor, s.bonus_armor, c, h, m, v].map(f64::to_bits)
                })
                .collect()
        })
        .collect::<Vec<Vec<_>>>();
    assert_eq!(partition(&keys, 32).unwrap(), vec![0..32]);
    let screens: Vec<_> = options
        .iter()
        .map(|one| {
            base.screen_gear(one, workers, |items| {
                Ok(Equipment {
                    items,
                    full_plate: base.full_plate,
                    weapons: base.weapons,
                })
            })
            .unwrap()
        })
        .collect();
    let picks: Vec<_> = screens
        .iter()
        .map(|s| s.predictions().next().unwrap().0)
        .collect();
    let config = Comparison {
        branch: profile.branch(),
        timing: SlayerTiming::M70,
        duration_us: 120_000_000,
        seed: 634577,
        groups: PILOT,
        workers,
        batch_size: 32,
    };
    let (checks, n) = GearScreen::verify_many(screens, config, 2.).unwrap();
    let first = end(start);
    assert_eq!(n, 33);
    persist(&mut file, &checks, &picks, &[PILOT; 32], config.seed, tied);

    // Keep allocations surviving from the pilot in the charge.
    begin();
    let before = cpu_ns();
    let wall = std::time::Instant::now();
    let (checks, count, work) = match a[6].as_str() {
        "split" => {
            let (out, counts) = split(checks, &groups, workers);
            assert_eq!(counts, [short, long]);
            (out, short + long, short * SHORT + long * LONG)
        }
        "shared" => {
            let requests = checks.into_iter().zip(groups).collect();
            let (out, n, work) = GearCheck::confirm_prefixes(requests, workers).unwrap();
            assert_eq!((n, work), (union, (union - long) * SHORT + long * LONG));
            (out, n, work)
        }
        _ => panic!(),
    };
    let elapsed = wall.elapsed().as_nanos();
    let cpu = cpu_ns() - before;
    let second = end(start);
    let next = config
        .seed
        .wrapping_add(0x9e37_79b9_7f4a_7c15u64.wrapping_mul((PILOT as u64) << 32));
    let (ratios, deltas, positive) = persist(&mut file, &checks, &picks, &groups, next, tied);
    for (peak, live) in [first, second] {
        assert!(peak > 0 && live <= peak && peak <= MAX_HEAP);
    }
    let status = fs::read_to_string("/proc/self/status").unwrap();
    let hwm: usize = status
        .lines()
        .find(|line| line.starts_with("VmHWM:"))
        .unwrap()
        .split_whitespace()
        .nth(1)
        .unwrap()
        .parse()
        .unwrap();
    println!("{PILOT},{SHORT},{LONG},{short},{long},{union},{count},{work},{ratios},{deltas},{positive},{},{},{},{},{hwm},{cpu},{elapsed}",first.0,first.1,second.0,second.1);
    black_box((checks, keys));
}
